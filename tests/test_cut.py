from desk.forms import desk_url
from tests.scenarios import ClassroomCase, desk_state, emit, parse_page, sample


class CutTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.scenario.prepare()

    def test_edge_trim_receipt(self):
        lesson = self.scenario
        z = lesson.offer('A', 'z')
        form = lesson.claim(z)
        first = lesson.submit(form, 'cut')
        self.assertEqual((first['status'], first['bridge']), ('cut', 'z'))
        self.assertTrue(first['receipt'])
        self.assertEqual(lesson.submit(form, 'cut'), first)
        page = lesson.page(z['desk_url'])
        self.assertEqual(desk_state(page), first)
        self.assertEqual(parse_page(page).forms, [])
        diagram = lesson.finish('edge')['diagram']
        self.assertEqual(diagram['cut_bridges'], ('z',))
        self.assertEqual(len(diagram['receipts']), 1)
        self.assertEqual(diagram['receipts'][0]['receipt_id'], first['receipt'])

    def test_wrong_desk(self):
        lesson = self.scenario
        z = lesson.offer('A', 'z')
        action = z['offer']['action_id']
        wrong = desk_url('lesson', 'B', action)
        self.assertEqual(lesson.http(desk_url('lesson', 'A', action + 20))[0], 404)
        self.assertEqual(lesson.http(wrong)[0], 404)
        self.assertEqual(lesson.http(z['desk_url'], b'classroom=lesson&desk=A&action=1&choice=cut')[0], 400)
        form = lesson.claim(z)
        self.assertEqual(lesson.http(wrong, form.body('cut'))[0], 400)
        wrong_body = form.body('cut').replace(b'desk=A', b'desk=B')
        self.assertEqual(lesson.http(wrong, wrong_body)[0], 404)
        self.assertEqual(desk_state(lesson.page(z['desk_url']))['status'], 'claimed')
        self.assertEqual(lesson.submit(form, 'decline')['status'], 'declined')
        self.assertEqual(lesson.finish('no-cut')['diagram']['receipts'], ())

    def test_original_form_after_new_offer(self):
        lesson = self.scenario
        template = sample()
        template['sheet_id'] = 'lantern-extra'
        template['nodes'].append(3)
        template['bridges'].append({'id': 'w', 'ends': [0, 3]})
        lesson.prepare('extra', template)
        z = lesson.offer('A', 'z', 'extra')
        old = lesson.claim(z)
        cut = lesson.submit(old, 'cut')
        w = lesson.offer('A', 'w', 'extra')
        new = lesson.claim(w)
        self.assertNotEqual(old.address, new.address)
        self.assertEqual(lesson.submit(old, 'cut'), cut)
        self.assertEqual(desk_state(lesson.page(w['desk_url']))['status'], 'claimed')
        lesson.submit(new, 'decline')
        diagram = lesson.finish('extra-review', 'extra')['diagram']
        self.assertEqual(diagram['cut_bridges'], ('z',))
        self.assertEqual([receipt['action_id'] for receipt in diagram['receipts']], [cut['action']])

    def test_cut_wins(self):
        lesson = self.scenario
        z = lesson.offer('A', 'z')
        form = lesson.claim(z)
        cut = lesson.submit(form, 'cut')
        self.assertEqual(cut['status'], 'cut')
        self.assertTrue(cut['receipt'])
        self.assertEqual(lesson.submit(form, 'decline'), cut)
        reconciled = lesson.reconcile(z)
        self.assertEqual(reconciled['status'], 'cut')
        self.assertEqual(reconciled['receipt']['receipt_id'], cut['receipt'])

    def test_pending_cut_compatible_trim(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        lesson.hold_report(x)
        form_x = lesson.claim(x)
        cut_x = lesson.submit(form_x, 'cut')
        self.assertEqual(cut_x['status'], 'cut')
        self.assertEqual(lesson.reconcile(x)['status'], 'pending')
        waiting = lesson.offer('B', 'y')
        self.assertEqual(waiting['status'], 'pending')
        self.assertIsNone(waiting['offer'])
        self.assertNotIn('desk_url', waiting)
        z = lesson.offer('B', 'z')
        cut_z = lesson.submit(lesson.claim(z), 'cut')
        self.assertEqual((cut_z['status'], cut_z['bridge']), ('cut', 'z'))
        self.assertEqual(lesson.offer('B', 'y')['status'], 'pending')
        lesson.release_report(x)
        verified = lesson.reconcile(x)
        self.assertEqual(verified['status'], 'cut')
        self.assertEqual(verified['receipt']['receipt_id'], cut_x['receipt'])
        self.assertEqual(desk_state(lesson.page(x['desk_url'])), cut_x)
        diagram = lesson.finish('cut-review')['diagram']
        self.assertEqual(diagram['cut_bridges'], ('x', 'z'))
        self.assertEqual(dict(diagram['centers']), {'莲心': True})
        self.assertEqual([r['receipt_id'] for r in diagram['receipts']], [cut_x['receipt'], cut_z['receipt']])

    def test_claimed_before_cut(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        self.assertEqual(lesson.offer('B', 'y')['status'], 'pending')
        lesson.claim(x)
        self.assertEqual(lesson.reconcile(x)['status'], 'pending')
        self.assertEqual(lesson.offer('B', 'y')['detached'], ('莲心',))
        self.assertEqual(lesson.offer('B', 'z')['status'], 'offered')

    def test_verified_cut_blocks_conflict(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        lesson.submit(lesson.claim(x), 'cut')
        self.assertEqual(lesson.reconcile(x)['status'], 'cut')
        result = lesson.offer('B', 'y')
        self.assertEqual((result['status'], result['detached']), ('blocked', ('莲心',)))
        self.assertIsNone(result['offer'])
        self.assertNotIn('desk_url', result)

    def test_decline_fences_held_form(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        held_form = lesson.claim(x)
        lesson.hold_report(x)
        decline = lesson.submit(held_form, 'decline')
        self.assertEqual((decline['status'], decline['receipt']), ('declined', None))
        unknown = lesson.reconcile(x)
        waiting = lesson.offer('B', 'y')
        self.assertEqual((unknown['status'], waiting['status']), ('pending', 'pending'))
        self.assertNotIn('desk_url', waiting)
        lesson.release_report(x)
        self.assertEqual(lesson.reconcile(x)['status'], 'declined')
        y = lesson.offer('B', 'y')
        cut_y = lesson.submit(lesson.claim(y), 'cut')
        self.assertEqual((cut_y['status'], cut_y['bridge']), ('cut', 'y'))
        lesson.reopen()
        replay = lesson.submit(held_form, 'cut')
        self.assertEqual(replay, decline)
        self.assertEqual(desk_state(lesson.page(x['desk_url'])), decline)
        diagram = lesson.finish('declined-review')['diagram']
        self.assertEqual(diagram['cut_bridges'], ('y',))
        self.assertEqual(dict(diagram['centers']), {'莲心': True})
        self.assertEqual([r['receipt_id'] for r in diagram['receipts']], [cut_y['receipt']])
        expected = {'y_before_report': 'pending', 'y_after_report': 'cut', 'replay': 'declined', 'x_receipt': None}
        actual = {'y_before_report': waiting['status'], 'y_after_report': cut_y['status'],
                  'replay': replay['status'], 'x_receipt': replay['receipt']}
        emit('v6', {'sheet': sample(), 'sequence': ['领 x', '放弃 x', '暂扣回报', '核实', '剪 y', '重投 x']},
             expected, actual, {'cut': ['y'], '莲心': True},
             {'cut': list(diagram['cut_bridges']), **dict(diagram['centers'])},
             ['desk/forms.py', 'desk/decisions.py', 'teacher/reconcile.py', 'review/diagram.py'],
             '重投原表单读到未剪且无原收据。手查仅删 y 时 x 仍通向莲心。')

    def test_held_decline(self):
        lesson = self.scenario
        x = lesson.offer('A', 'x')
        form = lesson.claim(x)
        lesson.hold_report(x)
        lesson.submit(form, 'decline')
        self.assertEqual(lesson.reconcile(x)['status'], 'pending')
        self.assertEqual(lesson.offer('B', 'y')['status'], 'pending')
        self.assertEqual(lesson.offer('B', 'z')['status'], 'offered')
        lesson.release_report(x)
        self.assertEqual(lesson.reconcile(x)['status'], 'declined')
        self.assertEqual(lesson.offer('B', 'y')['status'], 'offered')
