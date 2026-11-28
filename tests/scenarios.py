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
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
