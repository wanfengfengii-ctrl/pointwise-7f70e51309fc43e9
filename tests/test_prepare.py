from tests.scenarios import ClassroomCase, emit, parse_page, sample


class PrepareTests(ClassroomCase):
    def test_preview_parallel_bridges(self):
        lesson = self.scenario
        lesson.prepare(publish=False)
        comparisons = [(['x'], True), (['y'], True), (['x', 'y'], False), (['z'], True)]
        actual = []
        pages = []
        for bridges, supported in comparisons:
            card = lesson.command('brief', classroom='lesson', sheet='lantern',
                                  steps=[{'label': '对照', 'bridges': bridges}])['card']
            result = dict(card['previews'][0]['centers'])['莲心']
            self.assertIs(result, supported)
            actual.append(result)
            page = lesson.page('/brief?classroom=lesson')
            expected_label = '莲心：连通' if supported else '莲心：失连'
            self.assertIn(expected_label, page)
            pages.append('连通' if '莲心：连通' in page else '失连')
        emit('v1', {'sheet': sample(), 'removed': [entry[0] for entry in comparisons]},
             [True, True, False, True], actual, ['连通', '连通', '失连', '连通'], pages,
             ['pattern/connectivity.py', 'brief/preview.py', 'brief/pages.py'],
             '手查 x、y 两条并联线，剩一条可达莲心。z 不通往莲心。')

    def test_empty_preview(self):
        lesson = self.scenario
        lesson.prepare(publish=False)
        card = lesson.command('brief', classroom='lesson', sheet='lantern',
                              steps=[{'label': '观察原样', 'bridges': []}])['card']
        self.assertEqual(card['previews'], ({'removed': (), 'centers': (('莲心', True),), 'detached': ()},))
        self.assertIn('累计假剪 无', lesson.page('/brief?classroom=lesson'))
        empty = lesson.command('brief', classroom='lesson', sheet='lantern', steps=[])['card']
        self.assertEqual(empty['previews'], ())
        self.assertIn('带课卡无工序', lesson.page('/brief?classroom=lesson'))

    def test_ordered_steps(self):
        lesson = self.scenario
        lesson.prepare(publish=False)
        steps = [{'label': '先修外缘', 'bridges': ['z']}, {'label': '试剪甲桥', 'bridges': ['x']},
                 {'label': '再试乙桥', 'bridges': ['y']}]
        card = lesson.command('brief', classroom='lesson', sheet='lantern', steps=steps)['card']
        self.assertEqual([preview['removed'] for preview in card['previews']],
                         [('z',), ('x', 'z'), ('x', 'y', 'z')])
        self.assertEqual([preview['detached'] for preview in card['previews']], [(), (), ('莲心',)])
        page = parse_page(lesson.page('/brief?classroom=lesson'))
        self.assertEqual([attrs['data-step'] for tag, attrs in page.elements if tag == 'li'],
                         ['先修外缘', '试剪甲桥', '再试乙桥'])
        self.assertEqual(lesson.offer('B', 'y')['status'], 'offered')

    def test_detached_center_rejected(self):
        lesson = self.scenario
        bad = sample()
        bad['bridges'] = bad['bridges'][2:]
        with self.assertRaisesRegex(ValueError, '莲心'):
            lesson.command('load', template=bad)
        with self.assertRaises(LookupError):
            lesson.command('bind', classroom='lesson', sheet='lantern')
        lesson.prepare(publish=False)
        self.assertEqual(lesson.http('/brief?classroom=lesson')[0], 404)

    def test_unknown_endpoint(self):
        lesson = self.scenario
        bad = sample()
        bad['bridges'][0]['ends'][1] = 99
        with self.assertRaisesRegex(ValueError, '99'):
            lesson.command('load', template=bad)
        with self.assertRaises(LookupError):
            lesson.command('bind', classroom='lesson', sheet='lantern')
        self.assertEqual(lesson.command('load', template=sample())['status'], 'loaded')

    def test_multiple_centers(self):
        lesson = self.scenario
        bad = sample()
        bad['nodes'].append(3)
        bad['centers']['梅心'] = 3
        with self.assertRaisesRegex(ValueError, '梅心'):
            lesson.command('load', template=bad)
        with self.assertRaises(LookupError):
            lesson.command('bind', classroom='lesson', sheet='lantern')
        bad['bridges'].append({'id': 'w', 'ends': [0, 3]})
        lesson.prepare(template=bad)
        result = lesson.offer('A', 'w')
        self.assertEqual((result['status'], result['detached']), ('blocked', ('梅心',)))
        self.assertIsNone(result['offer'])

    def test_sheet_identity(self):
        lesson = self.scenario
        initial = lesson.command('load', template=sample())
        reordered = sample()
        reordered['nodes'].reverse()
        reordered['bridges'].reverse()
        for entry in reordered['bridges']:
            entry['ends'].reverse()
        self.assertEqual(lesson.command('load', template=reordered), initial)
        changed = sample()
        changed['bridges'][2]['id'] = 'w'
        with self.assertRaisesRegex(ValueError, '已绑定不同内容'):
            lesson.command('load', template=changed)
        lesson.prepare()
        self.assertEqual(lesson.offer('A', 'z')['status'], 'offered')
        with self.assertRaisesRegex(ValueError, '未知纸桥'):
            lesson.offer('B', 'w')

    def test_unknown_brief_line(self):
        lesson = self.scenario
        lesson.prepare(publish=False)
        with self.assertRaisesRegex(ValueError, "未知纸桥 'q'"):
            lesson.command('brief', classroom='lesson', sheet='lantern',
                           steps=[{'label': '未登记', 'bridges': ['q']}])
        self.assertEqual(lesson.http('/brief?classroom=lesson')[0], 404)
        result = lesson.offer('A', 'z')
        self.assertEqual(result['status'], 'blocked')
        self.assertNotIn('desk_url', result)

    def test_invalid_later_step(self):
        lesson = self.scenario
        lesson.prepare(publish=False)
        invalid = [{'label': '先修外缘', 'bridges': ['z']}, {'label': '后试 q', 'bridges': ['q']}]
        with self.assertRaisesRegex(ValueError, '工序 2'):
            lesson.command('brief', classroom='lesson', sheet='lantern', steps=invalid)
        self.assertEqual(lesson.http('/brief?classroom=lesson')[0], 404)
        lesson.command('brief', classroom='lesson', sheet='lantern',
                       steps=[{'label': '原卡', 'bridges': ['x']}])
        before = lesson.page('/brief?classroom=lesson')
        with self.assertRaisesRegex(ValueError, '工序 2'):
            lesson.command('brief', classroom='lesson', sheet='lantern', steps=invalid)
        self.assertEqual(lesson.page('/brief?classroom=lesson'), before)
