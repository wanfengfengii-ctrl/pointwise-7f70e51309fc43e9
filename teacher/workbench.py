import argparse
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from html import escape
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener

from brief.pages import render_brief_page
from brief.publish import publish_brief
from brief.repository import initialize_brief_store
from desk.decisions import CutReceipt, DeskOutcome, initialize_desk_results, read_desk_outcome
from desk.forms import MenuChoiceConflict, desk_url, parse_desk_address
from desk.pages import handle_desk_post, render_desk_page
from pattern.connectivity import measure_support
from pattern.repository import initialize_pattern_store, load_sheet
from review.archive import finish_classroom, get_review, initialize_review_archive
from review.pages import render_review_page
from teacher.classroom import bind_classroom, initialize_classrooms
from teacher.clearance import issue_offer
from teacher.ledger import initialize_offer_ledger
from teacher.menu import issue_menu
from teacher.reconcile import OutcomeReader, reconcile_offer


def open_database(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=5)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_database(path: str | Path) -> None:
    with closing(open_database(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        initialize_pattern_store(db)
        initialize_classrooms(db)
        initialize_offer_ledger(db)
        initialize_brief_store(db)
        initialize_desk_results(db)
        initialize_review_archive(db)


def run_teacher_command(db: sqlite3.Connection, command: str, *,
                        reader: OutcomeReader | None = None, **values) -> dict:
    if command == 'load':
        sheet = load_sheet(db, values['template'])
        return {'status': 'loaded', 'sheet': sheet.as_template(), 'support': dict(measure_support(sheet).centers)}
    if command == 'bind':
        classroom = bind_classroom(db, values['classroom'], values['sheet'])
        return {'status': 'bound', 'classroom': asdict(classroom)}
    if command == 'brief':
        card = publish_brief(db, values['classroom'], values['sheet'], values['steps'])
        return {'status': 'published', 'card': asdict(card)}
    if command == 'offer':
        result = issue_offer(db, values['classroom'], values['desk'], values['bridge'])
        response = asdict(result)
        if result.offer is not None:
            offer = result.offer
            response['desk_url'] = desk_url(offer.classroom_id, offer.desk_id, offer.action_id)
        return response
    if command == 'menu':
        decision = issue_menu(db, values['classroom'], values['request'])
        response = asdict(decision)
        if decision.menus is not None:
            response['menus'] = {}
            for desk_id, offer in decision.menus.items():
                from teacher.menu import menu_options_for
                response['menus'][desk_id] = {
                    'action_id': offer.action_id,
                    'options': list(menu_options_for(db, offer)),
                    'desk_url': desk_url(offer.classroom_id, offer.desk_id, offer.action_id),
                }
        return response
    if command == 'reconcile':
        return asdict(reconcile_offer(db, values['classroom'], values['desk'], values['action'], reader))
    if command == 'finish':
        return asdict(finish_classroom(db, values['classroom'], values['review'], reader))
    if command == 'read-review':
        diagram = get_review(db, values['review'])
        if diagram is None:
            raise LookupError('该图号无已签课后图')
        return {'status': 'found', 'diagram': asdict(diagram)}
    raise ValueError(f'未知教师命令 {command!r}')


def remote_outcome_reader(base_url: str) -> OutcomeReader:
    opener = build_opener(ProxyHandler({}))

    def read(classroom_id: str, desk_id: str, action_id: int) -> DeskOutcome | None:
        address = base_url.rstrip('/') + desk_url(classroom_id, desk_id, action_id, outcome=True)
        try:
            with opener.open(address, timeout=10) as response:
                data = json.load(response)
            if not isinstance(data, dict) or type(data.get('action_id')) is not int:
                return None
            raw_receipt = data['receipt']
            if raw_receipt is not None:
                if type(raw_receipt['action_id']) is not int:
                    return None
                data['receipt'] = CutReceipt(**raw_receipt)
            return DeskOutcome(**data)
        except HTTPError as error:
            error.close()
            return None
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            return None

    return read


def _query_value(query: str, key: str) -> str:
    values = parse_qs(query, strict_parsing=True, errors='strict', max_num_fields=1)
    if values.keys() != {key} or len(values[key]) != 1:
        raise ValueError(f'请求须提供一个 {key} 参数')
    return values[key][0]


def _document(fragment: str) -> str:
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>纸雕灯罩课堂</title><style>'
            'body{font:1rem/1.6 system-ui,sans-serif;background:#faf5ed;color:#27231e;margin:0}'
            'main{max-width:48rem;margin:2rem auto;padding:1.25rem}h1{line-height:1.25}'
            'button{font:inherit;margin:.5rem .75rem .5rem 0;padding:.4rem .8rem}'
            'a{color:#234f42}table{width:100%;border-collapse:collapse;text-align:left}'
            'caption{text-align:left;font-weight:bold}th,td{padding:.4rem;border-bottom:1px solid #a39887}'
            '</style><body>' + fragment + '</body></html>')


class WorkbenchHandler(BaseHTTPRequestHandler):
    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _html(self, code: int, fragment: str) -> None:
        self._send(code, 'text/html; charset=utf-8', _document(fragment).encode('utf-8'))

    def _error_page(self, code: int, error: Exception | str) -> None:
        self._html(code, f'<main><h1>请求未完成</h1><p>{escape(str(error))}</p></main>')

    def do_GET(self) -> None:
        try:
            address = urlsplit(self.path)
            with closing(open_database(self.server.db_path)) as db:
                if address.path == '/desk':
                    page = render_desk_page(db, *parse_desk_address(address.query))
                elif address.path == '/desk/outcome':
                    outcome = read_desk_outcome(db, *parse_desk_address(address.query))
                    if outcome is None:
                        raise LookupError('桌端尚无此原动作记录')
                    payload = json.dumps(asdict(outcome), ensure_ascii=False).encode('utf-8')
                    self._send(200, 'application/json; charset=utf-8', payload)
                    return
                elif address.path == '/brief':
                    page = render_brief_page(db, _query_value(address.query, 'classroom'))
                elif address.path == '/review':
                    page = render_review_page(db, _query_value(address.query, 'id'))
                else:
                    raise LookupError('未知课堂页面')
        except LookupError as error:
            self._error_page(404, error)
        except ValueError as error:
            self._error_page(400, error)
        except sqlite3.OperationalError:
            self._error_page(503, '课堂存储暂不可用')
        else:
            self._html(200, page)

    def do_POST(self) -> None:
        try:
            address = urlsplit(self.path)
            if address.path != '/desk':
                raise LookupError('未知课堂提交地址')
            identity = parse_desk_address(address.query)
            if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                self._error_page(415, '请使用原生动作表单提交')
                return
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 65536:
                raise ValueError('动作表单长度无效')
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError('动作表单未收齐')
            with closing(open_database(self.server.db_path)) as db:
                page = handle_desk_post(db, *identity, body)
        except LookupError as error:
            self._error_page(404, error)
        except MenuChoiceConflict as error:
            self._error_page(409, error)
        except ValueError as error:
            self._error_page(400, error)
        except sqlite3.OperationalError:
            self._error_page(503, '课堂存储暂不可用')
        else:
            self._html(200, page)


class _WorkbenchServer(ThreadingHTTPServer):
    def __init__(self, path: str | Path, port: int):
        self.db_path = Path(path).resolve()
        super().__init__(('127.0.0.1', port), WorkbenchHandler)


def create_server(path: str | Path, port: int = 0) -> ThreadingHTTPServer:
    initialize_database(path)
    return _WorkbenchServer(path, port)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='纸雕灯罩课堂教师工作台')
    parser.add_argument('--db', default='classroom.sqlite3', help='课堂 SQLite 文件')
    parser.add_argument('--desk-url', help='可信本机桌端回报地址，用于核实及签图')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init', help='初始化课堂库')
    commands.add_parser('serve', help='启动本机网页').add_argument('--port', type=int, default=8000)
    commands.add_parser('load', help='载入纸样').add_argument('file', type=Path)

    bind = commands.add_parser('bind', help='绑定课堂纸样')
    bind.add_argument('classroom')
    bind.add_argument('sheet')
    brief = commands.add_parser('brief', help='发布带课卡')
    brief.add_argument('classroom')
    brief.add_argument('sheet')
    brief.add_argument('file', type=Path)
    offer = commands.add_parser('offer', help='核定并发出剪线')
    offer.add_argument('classroom')
    offer.add_argument('desk', choices=('A', 'B'))
    offer.add_argument('bridge')
    menu = commands.add_parser('menu', help='为两桌签一对任选剪单')
    menu.add_argument('classroom')
    menu.add_argument('file', type=Path)
    reconcile = commands.add_parser('reconcile', help='核实桌端原动作')
    reconcile.add_argument('classroom')
    reconcile.add_argument('desk', choices=('A', 'B'))
    reconcile.add_argument('action', type=int)
    finish = commands.add_parser('finish', help='收班签图')
    finish.add_argument('classroom')
    finish.add_argument('review')
    commands.add_parser('read-review', help='复领课后图').add_argument('review')
    return parser


def main(argv: list[str] | None = None) -> int:
    values = vars(_parser().parse_args(argv))
    command = values.pop('command')
    path = values.pop('db')
    desk_base = values.pop('desk_url')
    try:
        if command == 'serve':
            with create_server(path, values['port']) as server:
                print(f'http://127.0.0.1:{server.server_port}', flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return 0
        initialize_database(path)
        if command == 'init':
            result = {'status': 'initialized'}
        else:
            if 'file' in values:
                if command == 'menu':
                    values['request'] = json.loads(values.pop('file').read_text(encoding='utf-8'))
                else:
                    field = 'template' if command == 'load' else 'steps'
                    values[field] = json.loads(values.pop('file').read_text(encoding='utf-8'))
            reader = remote_outcome_reader(desk_base) if desk_base else None
            with closing(open_database(path)) as db:
                result = run_teacher_command(db, command, reader=reader, **values)
    except (OSError, LookupError, ValueError, sqlite3.Error) as error:
        result = {'status': 'error', 'reason': str(error)}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 2 if result['status'] in ('pending', 'blocked', 'error') else 0


if __name__ == '__main__':
    raise SystemExit(main())
