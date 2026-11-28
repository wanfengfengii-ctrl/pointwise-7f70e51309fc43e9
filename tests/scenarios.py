import json
import subprocess
import sys
import unittest
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from desk.forms import desk_url
from teacher.workbench import create_server, open_database, remote_outcome_reader, run_teacher_command


ROOT = Path(__file__).resolve().parents[1]


def sample() -> dict:
    return json.loads((ROOT / 'samples' / 'lantern.json').read_text(encoding='utf-8'))


def teaching_steps() -> list[dict]:
    return [{'label': '留住莲心', 'bridges': ['x']},
            {'label': '对照失连', 'bridges': ['y']},
            {'label': '修去外缘', 'bridges': ['z']}]


def request(url: str, body: bytes | None = None) -> tuple[int, str, bytes]:
    incoming = Request(url, data=body)
    if body is not None:
        incoming.add_header('Content-Type', 'application/x-www-form-urlencoded')
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(incoming, timeout=12)
    except HTTPError as error:
        response = error
    with closing(response):
        return response.code, response.headers.get('Content-Type', 'text/plain'), response.read()


@contextmanager
def serving(server: ThreadingHTTPServer):
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@dataclass
class ReportGate:
    received: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        relay = self.server
        with relay.lock:
            target = relay.target
            held = self.path in relay.holds
            saved = None if held else relay.buffer.pop(self.path, None)
            gate = relay.gates.pop(self.path, None)
        status, media, body = request(target + self.path) if saved is None else saved
        if held and status == 200:
            with relay.lock:
                relay.buffer[self.path] = (status, media, body)
            self.send_error(503, 'Original report delivery held')
            return
        if gate is not None:
            gate.received.set()
            if not gate.release.wait(8):
                self.send_error(504, 'Original report delivery timed out')
                return
        self.send_response(status)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ReportRelay(ThreadingHTTPServer):
    def __init__(self, target: str):
        self.target = target
        self.lock = Lock()
        self.holds = set()
        self.buffer = {}
        self.gates = {}
        super().__init__(('127.0.0.1', 0), RelayHandler)


@dataclass(frozen=True)
class NativeForm:
    address: str
    fields: tuple[tuple[str, str], ...]
    choices: tuple[tuple[str, str], ...]

    def body(self, choice: str) -> bytes:
        button = next(pair for pair in self.choices if pair[1] == choice)
        return urlencode((*self.fields, button)).encode('ascii')


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []
        self.forms = []
        self._form = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        self.elements.append((tag, fields))
        if tag == 'form':
            self._form = (fields, [], [])
        elif self._form is not None and tag == 'input' and fields.get('type') == 'hidden':
            self._form[1].append((fields['name'], fields['value']))
        elif self._form is not None and tag == 'button' and fields.get('type') == 'submit':
            self._form[2].append((fields['name'], fields['value']))

    def handle_endtag(self, tag):
        if tag == 'form' and self._form is not None:
            fields, inputs, choices = self._form
            if fields.get('method', '').lower() == 'post':
                self.forms.append(NativeForm(fields['action'], tuple(inputs), tuple(choices)))
            self._form = None


def parse_page(body: str) -> _PageParser:
    page = _PageParser()
    page.feed(body)
    page.close()
    return page


def desk_state(body: str) -> dict:
    elements = parse_page(body).elements
    main = next(attributes for tag, attributes in elements if tag == 'main')
    return {'status': main['data-state'], 'action': int(main['data-action']),
            'classroom': main['data-classroom'], 'desk': main['data-desk'], 'bridge': main['data-bridge'],
            'receipt': next((attrs['data-receipt'] for tag, attrs in elements
                             if tag == 'output' and 'data-receipt' in attrs), None)}


class Scenario:
    def __enter__(self):
        with ExitStack() as resources:
            directory = resources.enter_context(TemporaryDirectory(prefix='paper-classroom-'))
            self.path = Path(directory) / 'classroom.sqlite3'
            self._desk_lifetime = resources.enter_context(ExitStack())
            self.relay = None
            self.reopen()
            self.relay = resources.enter_context(serving(ReportRelay(self.base_url)))
            self.relay_url = f'http://127.0.0.1:{self.relay.server_port}'
            self._resources = resources.pop_all()
        return self

    def __exit__(self, *exc):
        return self._resources.__exit__(*exc)

    def reopen(self):
        self._desk_lifetime.close()
        server = self._desk_lifetime.enter_context(serving(create_server(self.path)))
        self.base_url = f'http://127.0.0.1:{server.server_port}'
        if self.relay is not None:
            with self.relay.lock:
                self.relay.target = self.base_url

    def command(self, command: str, **values) -> dict:
        with closing(open_database(self.path)) as db:
            return run_teacher_command(db, command, reader=remote_outcome_reader(self.relay_url), **values)

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, '-B', '-m', 'teacher.workbench', '--db', str(self.path),
                               '--desk-url', self.relay_url, *args], cwd=ROOT,
                              capture_output=True, text=True, encoding='utf-8', timeout=20)

    def prepare(self, classroom: str = 'lesson', template: dict | None = None, *, publish: bool = True):
        if template is None:
            template = sample()
        self.command('load', template=template)
        self.command('bind', classroom=classroom, sheet=template['sheet_id'])
        if publish:
            self.command('brief', classroom=classroom, sheet=template['sheet_id'], steps=teaching_steps())

    def offer(self, desk: str, bridge: str, classroom: str = 'lesson') -> dict:
        return self.command('offer', classroom=classroom, desk=desk, bridge=bridge)

    def menu(self, request: dict, classroom: str = 'lesson') -> dict:
        return self.command('menu', classroom=classroom, request=request)

    def menu_desk(self, offered_menu: dict, desk: str) -> dict:
        return offered_menu['menus'][desk]

    def submit_value(self, form: NativeForm, choice_value: str) -> dict:
        body = urlencode((*form.fields, ('choice', choice_value))).encode('ascii')
        return desk_state(self.page(form.address, body))

    def submit_menu(self, form: NativeForm, bridge: str) -> dict:
        return self.submit_value(form, f'cut:{bridge}')

    def reconcile(self, offered: dict) -> dict:
        original = offered['offer']
        return self.command('reconcile', classroom=original['classroom_id'], desk=original['desk_id'],
                            action=original['action_id'])

    def finish(self, review: str, classroom: str = 'lesson') -> dict:
        return self.command('finish', classroom=classroom, review=review)

    def _report_path(self, offered: dict) -> str:
        offer = offered['offer']
        return desk_url(offer['classroom_id'], offer['desk_id'], offer['action_id'], outcome=True)

    def hold_report(self, offered: dict):
        with self.relay.lock:
            self.relay.holds.add(self._report_path(offered))

    def release_report(self, offered: dict):
        with self.relay.lock:
            self.relay.holds.remove(self._report_path(offered))

    def gate_report(self, offered: dict) -> ReportGate:
        gate = ReportGate()
        with self.relay.lock:
            self.relay.gates[self._report_path(offered)] = gate
        return gate

    def http(self, path: str, body: bytes | None = None) -> tuple[int, str]:
        code, _, data = request(self.base_url + path, body)
        return code, data.decode('utf-8', errors='replace')

    def page(self, path: str, body: bytes | None = None) -> str:
        code, data = self.http(path, body)
        if code != 200:
            raise AssertionError(f'HTTP {code} for {path}: {data}')
        return data

    def claim(self, offered: dict) -> NativeForm:
        page = parse_page(self.page(offered['desk_url']))
        if len(page.forms) != 1:
            raise AssertionError(f'预计一个可提交的原生表单，实际为 {len(page.forms)}')
        return page.forms[0]

    def submit(self, form: NativeForm, choice: str) -> dict:
        return desk_state(self.page(form.address, form.body(choice)))


class ClassroomCase(unittest.TestCase):
    def setUp(self):
        self.scenario = self.enterContext(Scenario())


def emit(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, sort_keys=True))


def run_menu_demo() -> None:
    """任选剪单完整课堂：签发、409、两桌独立选剪、迟报欠单、核回、重开固定、按图号领取。"""
    from samples.menu_requests import LANTERN as LANTERN_MENU
    with Scenario() as lesson:
        lesson.prepare()
        offered = lesson.menu(LANTERN_MENU)
        assert offered['status'] == 'offered', offered
        menu_a = offered['menus']['A']
        menu_b = offered['menus']['B']
        print('菜单签出：甲', menu_a['options'], '乙', menu_b['options'],
              '保底：甲 x、乙 z 均保留')

        # 首次向甲单提交菜单外的 z，返回 409，原单仍可办理。
        outside = (f"classroom=lesson&desk=A&action={menu_a['action_id']}&choice=cut:z").encode()
        code, _ = lesson.http(menu_a['desk_url'], outside)
        assert code == 409, code
        print('甲单首次选菜单外的 z -> HTTP', code, '（原单仍可办理）')

        # 乙先剪 z，无须等甲；甲随后用原页剪 y。
        cut_b = lesson.submit_menu(lesson.claim({'desk_url': menu_b['desk_url']}), 'z')
        form_a = lesson.claim({'desk_url': menu_a['desk_url']})
        held = {'offer': {'classroom_id': 'lesson', 'desk_id': 'A',
                          'action_id': menu_a['action_id']}}
        lesson.hold_report(held)
        cut_a = lesson.submit_menu(form_a, 'y')
        print('两桌实际选剪：甲', cut_a['bridge'], '乙', cut_b['bridge'], '（办理无先后要求）')

        # 甲回报暂扣：核实为待查，普通剪 x 须待查，签图列甲单原号。
        unknown = lesson.command('reconcile', classroom='lesson', desk='A',
                                 action=menu_a['action_id'])
        ordinary_x = lesson.offer('B', 'x')
        unfinished = lesson.finish('menu-demo')
        assert unknown['status'] == 'pending'
        assert ordinary_x['status'] == 'pending'
        assert unfinished['status'] == 'pending' and menu_a['action_id'] in unfinished['pending']
        print('迟报期间：甲单核实', unknown['status'], '；普通剪 x', ordinary_x['status'],
              '；签图欠单原号', unfinished['pending'])

        # 恢复回报，核实甲实剪 y；普通剪 x 按已核实剪痕拒办。
        lesson.release_report(held)
        verified = lesson.command('reconcile', classroom='lesson', desk='A',
                                  action=menu_a['action_id'])
        lesson.command('reconcile', classroom='lesson', desk='B', action=menu_b['action_id'])
        blocked_x = lesson.offer('B', 'x')
        assert verified['status'] == 'cut' and verified['bridge_id'] == 'y'
        assert blocked_x['status'] == 'blocked'
        print('核回后：甲单实剪', verified['bridge_id'], '；普通剪 x ->', blocked_x['status'])

        # 服务重开，甲用旧页改投 x，仍看到 y 的首张收据。
        lesson.reopen()
        replay = lesson.submit_menu(form_a, 'x')
        assert replay == cut_a and replay['receipt'] == cut_a['receipt']
        print('重开后甲旧页改投 x，仍领原终局：', replay['status'], replay['bridge'],
              replay['receipt'])

        # 签图只含实际剪痕 y、z 及两份对应收据，按原图号重领相同内容。
        signed = lesson.finish('menu-demo')
        assert signed['status'] == 'signed'
        diagram = signed['diagram']
        reread = lesson.command('read-review', review='menu-demo')['diagram']
        assert reread == diagram
        receipts = [(r['desk_id'], r['bridge_id'], r['receipt_id']) for r in diagram['receipts']]
        assert tuple(diagram['cut_bridges']) == ('y', 'z')
        assert sorted(receipts) == [('A', 'y', cut_a['receipt']), ('B', 'z', cut_b['receipt'])]
        print('签图剪痕', list(diagram['cut_bridges']), '收据', receipts)
        print('按原图号 menu-demo 重领内容一致：', reread['review_id'] == 'menu-demo')
        emit('v9',
             {'sheet': sample(), 'menu': LANTERN_MENU,
              'sequence': ['409 选 z', '乙剪 z', '甲剪 y（回报暂扣）', '核回', '重开改投', '签图']},
             {'conflict': 409, 'cuts': ['y', 'z']},
             {'conflict': code, 'cuts': list(diagram['cut_bridges'])},
             {'receipts': [('A', 'y'), ('B', 'z')]},
             {'receipts': [(r[0], r[1]) for r in receipts]},
             ['teacher/menu.py', 'desk/forms.py', 'desk/pages.py', 'teacher/reconcile.py',
              'review/diagram.py'],
             '菜单外首剪 409 不动原单；迟报只留待查，核回后图仅记实际剪痕与原收据。')


def main() -> int:
    with Scenario() as lesson:
        lesson.prepare()
        x = lesson.offer('A', 'x')
        lesson.hold_report(x)
        cut_x = lesson.submit(lesson.claim(x), 'cut')
        unknown = lesson.reconcile(x)
        y = lesson.offer('B', 'y')
        z = lesson.offer('B', 'z')
        cut_z = lesson.submit(lesson.claim(z), 'cut')
        lesson.release_report(x)
        verified = lesson.reconcile(x)
        result = lesson.finish('demo')
        diagram = result['diagram']
        actual = {'x_against_teacher': unknown['status'], 'y': y['status'], 'z': cut_z['status']}
        expected = {'x_against_teacher': 'pending', 'y': 'pending', 'z': 'cut'}
        downstream = {'cut': list(diagram['cut_bridges']), 'centers': dict(diagram['centers']),
                      'same_x_receipt': verified['receipt']['receipt_id'] == cut_x['receipt']}
        expected_diagram = {'cut': ['x', 'z'], 'centers': {'莲心': True}, 'same_x_receipt': True}
        if actual != expected or downstream != expected_diagram:
            raise AssertionError(f'课堂演示结果有误 {actual!r} {downstream!r}')
        emit('v5', {'sheet': sample(), 'A': '剪 x，教师回报暂扣', 'B': ['y', 'z']},
             expected, actual, expected_diagram, downstream,
             ['teacher/clearance.py', 'desk/decisions.py', 'teacher/reconcile.py', 'review/diagram.py'],
             'x、y 任留一条即有支撑，z 只连无花心节点。按网页首执核对教师回执。')
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    run_menu_demo()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
