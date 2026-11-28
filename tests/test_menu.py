import json

from samples.menu_requests import (
    CONFLICT as CONFLICT_REQ,
    CONFLICT_SHEET,
    LANTERN as LANTERN_REQ,
    THREE as THREE_REQ,
    check_samples,
    three_bridge_sheet,
)
from tests.scenarios import ClassroomCase, desk_state, parse_page, sample as sample_sheet


class MenuIssueTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.scenario.prepare()

    def test_lantern_menu_options_keep_minimum(self):
        lesson = self.scenario
        result = lesson.menu(LANTERN_REQ)
        self.assertEqual(result['status'], 'offered')
        a = result['menus']['A']
        b = result['menus']['B']
        self.assertEqual(a['options'], ['x', 'y'])
        self.assertEqual(b['options'], ['z'])
        self.assertTrue(a['desk_url'].endswith('desk=A&action=1'))
        self.assertTrue(b['desk_url'].endswith('desk=B&action=2'))
        # 保底项保留在签出选项里。
        self.assertIn('x', a['options'])
        self.assertIn('z', b['options'])

    def test_only_one_menu_pair_per_classroom(self):
        lesson = self.scenario
        first = lesson.menu(LANTERN_REQ)
        self.assertEqual(first['status'], 'offered')
        second = lesson.menu(LANTERN_REQ)
        self.assertEqual(second['status'], 'blocked')
        self.assertIsNone(second['menus'])

    def test_invalid_request_is_error_without_offer(self):
        lesson = self.scenario
        bad = {'A': {'candidates': ['x'], 'minimum': 'x'}}  # 缺 B 桌
        with self.assertRaises(ValueError):
            lesson.menu(bad)
        duplicate = {'A': {'candidates': ['x', 'x'], 'minimum': 'x'},
                     'B': {'candidates': ['z'], 'minimum': 'z'}}
        with self.assertRaisesRegex(ValueError, '唯一'):
            lesson.menu(duplicate)
        bad_minimum = {'A': {'candidates': ['x', 'y'], 'minimum': 'z'},
                       'B': {'candidates': ['z'], 'minimum': 'z'}}
        with self.assertRaisesRegex(ValueError, '保底'):
            lesson.menu(bad_minimum)

    def test_overlapping_candidates_rejected(self):
        lesson = self.scenario
        overlap = {'A': {'candidates': ['x'], 'minimum': 'x'},
                   'B': {'candidates': ['x', 'z'], 'minimum': 'z'}}
        with self.assertRaisesRegex(ValueError, '同一条纸桥'):
            lesson.menu(overlap)

    def test_minimum_pair_infeasible_returns_blocked(self):
        lesson = self.scenario
        lesson.command('load', template=CONFLICT_SHEET)
        lesson.command('bind', classroom='menu-conflict', sheet='menu-conflict')
        lesson.command('brief', classroom='menu-conflict', sheet='menu-conflict', steps=[])
        request = json.loads(json.dumps(CONFLICT_REQ))
        request['A']['minimum'] = 'x'
        request['B']['minimum'] = 'y1'
        result = lesson.menu(request, classroom='menu-conflict')
        self.assertEqual(result['status'], 'blocked')
        self.assertIsNone(result['menus'])
        self.assertIn('莲心', result['detached'])

    def test_conflict_sheet_saturated_and_feasible(self):
        lesson = self.scenario
        lesson.command('load', template=CONFLICT_SHEET)
        lesson.command('bind', classroom='menu-conflict', sheet='menu-conflict')
        lesson.command('brief', classroom='menu-conflict', sheet='menu-conflict', steps=[])
        result = lesson.menu(CONFLICT_REQ, classroom='menu-conflict')
        self.assertEqual(result['status'], 'offered')
        options = {desk: tuple(result['menus'][desk]['options']) for desk in ('A', 'B')}
        # 两桌保底均保留。
        self.assertIn('z', options['A'])
        self.assertIn('w', options['B'])
        # 签足：两桌候选里没有任何一项还能在不改变已选项时加入。
        candidates = {'A': set(CONFLICT_REQ['A']['candidates']),
                      'B': set(CONFLICT_REQ['B']['candidates'])}
        from pattern.connectivity import measure_support
        from pattern.repository import get_sheet
        from teacher.workbench import open_database
        with open_database(lesson.path) as db:
            sheet = get_sheet(db, 'menu-conflict')
        chosen = {desk: set(options[desk]) for desk in ('A', 'B')}
        for desk in ('A', 'B'):
            other = 'B' if desk == 'A' else 'A'
            for bridge in candidates[desk] - chosen[desk]:
                feasible = all(
                    measure_support(sheet, {bridge, partner}).all_connected
                    for partner in chosen[other])
                self.assertFalse(feasible, f'{desk} 桌还应能加 {bridge}，菜单未签足')
        # 任取两桌各一项都保住花心。
        for bridge_a in chosen['A']:
            for bridge_b in chosen['B']:
                self.assertTrue(measure_support(sheet, {bridge_a, bridge_b}).all_connected)

    def test_no_brief_blocks(self):
        lesson = self.scenario
        template = sample_sheet()
        template['sheet_id'] = 'lantern-nobrief'
        lesson.command('load', template=template)
        lesson.command('bind', classroom='nobrief', sheet='lantern-nobrief')
        result = lesson.menu(LANTERN_REQ, classroom='nobrief')
        self.assertEqual(result['status'], 'blocked')
        self.assertIsNone(result['menus'])


class MenuDeskTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.scenario.prepare()
        self.offered = self.scenario.menu(LANTERN_REQ)
        self.a = self.offered['menus']['A']
        self.b = self.offered['menus']['B']

    def test_claim_page_lists_options(self):
        lesson = self.scenario
        page = lesson.page(self.a['desk_url'])
        form = parse_page(page).forms[0]
        values = [value for _, value in form.choices]
        self.assertIn('cut:x', values)
        self.assertIn('cut:y', values)
        self.assertIn('decline', values)

    def test_out_of_menu_first_choice_409_then_still_claimable(self):
        lesson = self.scenario
        # 首次提交菜单外的桥，返回 409 且原单仍可办理。
        body = (f"classroom=lesson&desk=A&action={self.a['action_id']}&choice=cut:z").encode()
        code, _ = lesson.http(self.a['desk_url'], body)
        self.assertEqual(code, 409)
        valid = lesson.submit_menu(lesson.claim({'desk_url': self.a['desk_url']}), 'y')
        self.assertEqual((valid['status'], valid['bridge'], valid['receipt']),
                         ('cut', 'y', f"cut-{self.a['action_id']}"))

    def test_two_desks_choose_independently_and_review_records_actual(self):
        lesson = self.scenario
        # 乙先剪，无须等甲。
        cut_b = lesson.submit_menu(lesson.claim({'desk_url': self.b['desk_url']}), 'z')
        self.assertEqual(cut_b['bridge'], 'z')
        cut_a = lesson.submit_menu(lesson.claim({'desk_url': self.a['desk_url']}), 'y')
        self.assertEqual(cut_a['bridge'], 'y')
        lesson.command('reconcile', classroom='lesson', desk='A', action=self.a['action_id'])
        lesson.command('reconcile', classroom='lesson', desk='B', action=self.b['action_id'])
        diagram = lesson.finish('menu-review')['diagram']
        self.assertEqual(tuple(diagram['cut_bridges']), ('y', 'z'))
        receipts = {(r['desk_id'], r['bridge_id']) for r in diagram['receipts']}
        self.assertEqual(receipts, {('A', 'y'), ('B', 'z')})
        self.assertEqual(dict(diagram['centers']), {'莲心': True})

    def test_decline_releases_all_options(self):
        lesson = self.scenario
        lesson.submit(lesson.claim({'desk_url': self.a['desk_url']}), 'decline')
        lesson.submit_menu(lesson.claim({'desk_url': self.b['desk_url']}), 'z')
        lesson.command('reconcile', classroom='lesson', desk='A', action=self.a['action_id'])
        lesson.command('reconcile', classroom='lesson', desk='B', action=self.b['action_id'])
        # 甲放弃后 x、y 都释放，普通剪 x 可发。
        ordinary = lesson.offer('A', 'x')
        self.assertEqual(ordinary['status'], 'offered')

    def test_settled_offer_replay_keeps_original_receipt_after_reopen(self):
        lesson = self.scenario
        form = lesson.claim({'desk_url': self.a['desk_url']})
        first = lesson.submit_menu(form, 'y')
        lesson.command('reconcile', classroom='lesson', desk='A', action=self.a['action_id'])
        lesson.reopen()
        # 旧页改投菜单内另一座桥，仍领原终局。
        replay = lesson.submit_menu(form, 'x')
        self.assertEqual(replay, first)
        self.assertEqual(desk_state(lesson.page(self.a['desk_url'])), first)


class MenuPendingTests(ClassroomCase):
    def setUp(self):
        super().setUp()
        self.scenario.prepare()

    def test_pending_menu_options_cover_ordinary_offers(self):
        lesson = self.scenario
        lesson.menu(LANTERN_REQ)
        # 菜单未核前，每个选项桥的普通发单都须待查。
        for bridge in ('x', 'y', 'z'):
            self.assertEqual(lesson.offer('B', bridge)['status'], 'pending')

    def test_pending_old_offer_holds_menu(self):
        lesson = self.scenario
        lesson.command('load', template=three_bridge_sheet())
        lesson.command('bind', classroom='three', sheet='lantern-three')
        lesson.command('brief', classroom='three', sheet='lantern-three', steps=[])
        q = lesson.offer('A', 'q', classroom='three')
        self.assertEqual(q['status'], 'offered')
        # q 待查时，保底 x、y 的菜单须待查。
        held = lesson.menu(THREE_REQ, classroom='three')
        self.assertEqual(held['status'], 'pending')
        self.assertIsNone(held['menus'])
        # 普通剪外缘 z 不受影响。
        self.assertEqual(lesson.offer('B', 'z', classroom='three')['status'], 'offered')
        # 核实 q 已放弃后，菜单可签。
        lesson.submit(lesson.claim(q), 'decline')
        lesson.command('reconcile', classroom='three', desk='A', action=q['offer']['action_id'])
        signed = lesson.menu(THREE_REQ, classroom='three')
        self.assertEqual(signed['status'], 'offered')

    def test_held_report_blocks_finish_with_menu_action(self):
        lesson = self.scenario
        offered = lesson.menu(LANTERN_REQ)
        a = offered['menus']['A']
        held_offer = {'offer': {'classroom_id': 'lesson', 'desk_id': 'A',
                                'action_id': a['action_id']}}
        form_a = lesson.claim({'desk_url': a['desk_url']})
        lesson.hold_report(held_offer)
        lesson.submit_menu(form_a, 'y')
        unknown = lesson.command('reconcile', classroom='lesson', desk='A',
                                 action=a['action_id'])
        self.assertEqual(unknown['status'], 'pending')
        # 迟报期间签图须列甲单原号。
        result = lesson.finish('held-menu')
        self.assertEqual(result['status'], 'pending')
        self.assertIn(a['action_id'], result['pending'])
        lesson.release_report(held_offer)
        verified = lesson.command('reconcile', classroom='lesson', desk='A',
                                  action=a['action_id'])
        self.assertEqual(verified['status'], 'cut')
        self.assertEqual(verified['bridge_id'], 'y')


class MenuSampleTests(ClassroomCase):
    def test_sample_support_facts(self):
        observed = check_samples()
        self.assertIn('lantern', observed)
        self.assertIn('menu-conflict', observed)
        self.assertIn('lantern-three', observed)
