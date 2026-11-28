import json
from concurrent.futures import ThreadPoolExecutor

from tests.scenarios import ClassroomCase, desk_state, emit, parse_page, sample


class ReviewTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.scenario.prepare()

    def test_pending_prevents_review(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        lesson.hold_report(x)
        cut = lesson.submit(lesson.claim(x), 'cut')
        failed = lesson.cli('finish', 'lesson', 'first')
        self.assertEqual(failed.returncode, 2, failed.stderr)
        result = json.loads(failed.stdout)
        self.assertEqual(result, {'status': 'pending', 'pending': [cut['action']], 'diagram': None})
        missing = lesson.http('/review?id=first')[0]
        self.assertEqual(missing, 404)
        lesson.release_report(x)
        signed = lesson.cli('finish', 'lesson', 'first')
        self.assertEqual(signed.returncode, 0, signed.stderr)
        result = json.loads(signed.stdout)
        self.assertEqual(result['status'], 'signed')
        diagram = result['diagram']
        self.assertEqual(diagram['cut_bridges'], ['x'])
        self.assertEqual([r['receipt_id'] for r in diagram['receipts']], [cut['receipt']])
        self.assertEqual(lesson.offer('B', 'z')['status'], 'blocked')
        emit('v7', {'held': cut['action'], 'graph': sample()},
             {'exit': 2, 'page': 404}, {'exit': failed.returncode, 'page': missing},
             {'cut': ['x'], 'same_receipt': True}, {'cut': diagram['cut_bridges'],
             'same_receipt': diagram['receipts'][0]['receipt_id'] == cut['receipt']},
             ['review/collect.py', 'review/archive.py', 'review/diagram.py'],
             '按提交先后划分待查窗口。图只含网页真正提交的 x，收据逐笔比对。')

    def test_unclaimed_offer(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        result = lesson.finish('open-offer')
        self.assertEqual(result, {'status': 'pending', 'pending': (x['offer']['action_id'],), 'diagram': None})
        self.assertEqual(lesson.http('/review?id=open-offer')[0], 404)
        lesson.submit(lesson.claim(x), 'decline')
        self.assertEqual(lesson.finish('open-offer')['diagram']['cut_bridges'], ())

    def test_offer_before_signature(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        first = lesson.submit(lesson.claim(x), 'cut')
        gate = lesson.gate_report(x)
        with ThreadPoolExecutor(max_workers=1) as executor:
            finish = executor.submit(lesson.finish, 'interleaved')
            try:
                self.assertTrue(gate.received.wait(5), '未收到桌端实际回报')
                z = lesson.offer('B', 'z')
                self.assertEqual(z['status'], 'offered')
            finally:
                gate.release.set()
            interim = finish.result(timeout=12)
        self.assertEqual(interim, {'status': 'pending', 'pending': (z['offer']['action_id'],), 'diagram': None})
        self.assertEqual(lesson.http('/review?id=interleaved')[0], 404)
        second = lesson.submit(lesson.claim(z), 'cut')
        final = lesson.finish('interleaved')['diagram']
        self.assertEqual(final['cut_bridges'], ('x', 'z'))
        self.assertEqual([r['receipt_id'] for r in final['receipts']], [first['receipt'], second['receipt']])

    def test_only_actual_cuts(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        lesson.submit(lesson.claim(x), 'decline')
        self.assertEqual(lesson.reconcile(x)['status'], 'declined')
        y = lesson.offer('B', 'y')
        cut = lesson.submit(lesson.claim(y), 'cut')
        diagram = lesson.finish('actual')['diagram']
        self.assertEqual(diagram['cut_bridges'], ('y',))
        self.assertEqual(dict(diagram['centers']), {'莲心': True})
        self.assertEqual([r['receipt_id'] for r in diagram['receipts']], [cut['receipt']])
        marks = {bridge['bridge_id']: bridge['cut'] for bridge in diagram['bridge_marks']}
        self.assertEqual(marks, {'x': False, 'y': True, 'z': False})

    def test_reopen_frozen_diagram(self):
        lesson = self.scenario
        z = lesson.offer('A', 'z')
        cut = lesson.submit(lesson.claim(z), 'cut')
        before = lesson.finish('fixed')['diagram']
        before_page = lesson.page('/review?id=fixed')
        lesson.reopen()
        reopened = lesson.command('read-review', review='fixed')['diagram']
        self.assertEqual(reopened, before)
        self.assertEqual(lesson.page('/review?id=fixed'), before_page)
        self.assertEqual(reopened['sheet_id'], 'lantern')
        self.assertEqual(reopened['receipts'][0]['receipt_id'], cut['receipt'])
        self.assertEqual(lesson.finish('fixed')['diagram'], before)
        with self.assertRaisesRegex(ValueError, '原图号'):
            lesson.finish('new-number')
        lesson.prepare('next')
        with self.assertRaisesRegex(ValueError, '另一课堂'):
            lesson.finish('fixed', 'next')
        self.assertEqual(lesson.command('read-review', review='fixed')['diagram'], before)

    def test_receipt_provenance(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        z = lesson.offer('B', 'z')
        trim = lesson.submit(lesson.claim(z), 'cut')
        bridge = lesson.submit(lesson.claim(x), 'cut')
        signed = lesson.finish('proof')['diagram']
        lesson.reopen()
        reopened = lesson.command('read-review', review='proof')['diagram']
        self.assertEqual(reopened, signed)
        expected = [
            {'action_id': x['offer']['action_id'], 'desk_id': 'A', 'bridge_id': 'x',
             'receipt_id': bridge['receipt'], 'classroom_id': 'lesson'},
            {'action_id': z['offer']['action_id'], 'desk_id': 'B', 'bridge_id': 'z',
             'receipt_id': trim['receipt'], 'classroom_id': 'lesson'},
        ]
        self.assertEqual(list(reopened['receipts']), expected)
        page = parse_page(lesson.page('/review?id=proof'))
        rows = [attrs for tag, attrs in page.elements if tag == 'li' and 'data-receipt' in attrs]
        shown = [(int(row['data-action']), row['data-desk'], row['data-bridge'], row['data-receipt'])
                 for row in rows]
        expected_rows = [(r['action_id'], r['desk_id'], r['bridge_id'], r['receipt_id']) for r in expected]
        self.assertEqual(shown, expected_rows)
        emit('v8', {'review': 'proof', 'sheet': 'lantern', 'cut_in_order': ['z', 'x']},
             expected, list(reopened['receipts']), expected_rows, shown,
             ['review/archive.py', 'review/snapshot.py', 'review/pages.py'],
             '从每份网页原收据和老师原单独立核对出处，展示按原动作号排列。')

    def test_unknown_diagram(self):
        lesson = self.scenario
        self.assertEqual(lesson.http('/review?id=missing')[0], 404)
        with self.assertRaises(LookupError):
            lesson.command('read-review', review='missing')
        result = lesson.cli('read-review', 'missing')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'error')

    def test_reinitialize_preserves_work(self):
        lesson = self.scenario
        z = lesson.offer('A', 'z')
        form = lesson.claim(z)
        original = lesson.submit(form, 'cut')
        verified = lesson.reconcile(z)
        signed = lesson.finish('saved')['diagram']
        brief = lesson.page('/brief?classroom=lesson')
        open_offer = None
        lesson.prepare('next')
        open_offer = lesson.offer('B', 'x', 'next')
        held = lesson.claim(open_offer)
        for _ in range(2):
            result = lesson.cli('init')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {'status': 'initialized'})
        lesson.reopen()
        self.assertEqual(lesson.page('/brief?classroom=lesson'), brief)
        self.assertEqual(desk_state(lesson.page(z['desk_url'])), original)
        self.assertEqual(lesson.reconcile(z), verified)
        self.assertEqual(lesson.command('read-review', review='saved')['diagram'], signed)
        self.assertEqual(lesson.submit(held, 'decline')['status'], 'declined')
