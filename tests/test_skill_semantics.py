"""Interpretation must explain the stored values without normalizing or writing them."""
import copy
import unittest

import skill_semantics as s


def values(**changes):
    data = {offset: 1 if mode == 'scale' else 0
            for start, step, names, mode in s.STAT_BLOCKS
            for offset in (start + i * step for i in range(len(names)))}
    data.update({0xfa: 0, 0x100: [], 0x68: 0, 0x73: 0, 0x74: 0, 0x75: 0,
                 0x110: 0, 0x119: 0, 0x120: [], 0x130: 0,
                 0x1f0: [], 0x200: [], 0x210: '', 0x220: '', 0x2b8: ''})
    for start in (0x76, 0x7e):
        data.update({start + delta: 0 for delta in (0, 2, 4, 6)})
    data.update({int(offset, 16): value for offset, value in changes.items()})
    return data


class SkillSemanticsTests(unittest.TestCase):
    def test_damage_scale_and_text_are_separate(self):
        data = values(fa=25, **{'100': [90], '38': ['80'], '75': 2})
        self.assertIn('×0.9 (90% of damage)', s.effect(data.__getitem__))
        self.assertIn('10% reduction', s.effect(data.__getitem__))
        self.assertIn('does not change the mechanical effect', s.field_help(0x38))
        data[0x100] = [80]
        self.assertIn('20% reduction', s.effect(data.__getitem__))
        data[0x100] = [150, 7]
        text = s.effect(data.__getitem__)
        self.assertIn('50% increase', text)
        self.assertIn('additional parameters unresolved: [7]', text)

    def test_flat_heal_percent_heal_and_override_have_different_units(self):
        data = values(fa=9, **{'100': [10]})
        self.assertIn('Flat HP healing / healing addition +10', s.effect(data.__getitem__))
        data[0xfa] = 10
        self.assertIn('10% of evaluated max HP', s.effect(data.__getitem__))
        self.assertIn('rounds up', s.effect(data.__getitem__))
        data[0xfa] = 49
        self.assertIn('not percentage scaling', s.effect(data.__getitem__))
        self.assertNotIn('90% reduction', s.effect(data.__getitem__))

    def test_comparisons_and_dynamic_operands_preserve_context(self):
        data = values(**{'76': 3, '78': 1016, '7a': 5, '7c': 30})
        text = s.condition(data.__getitem__, 0x76)
        self.assertIn('random roll 0–99 < 30', text)
        self.assertIn('30% activation chance', text)
        data[0x78], data[0x7c] = 1017, 1005
        self.assertIn('Lck ÷ 2%', s.condition(data.__getitem__, 0x76))
        data[0x76] = 7
        self.assertIn('of current −', s.condition(data.__getitem__, 0x76))
        self.assertNotIn('activation chance', s.condition(data.__getitem__, 0x76))
        data[0x76], data[0x78], data[0x7a], data[0x7c] = 3, 1012, 4, 1014
        self.assertIn('current HP ≥ half max HP (rounded down)', s.condition(data.__getitem__, 0x76))

    def test_no_fake_chance_for_random_rhs_or_unknown_operand(self):
        data = values(**{'76': 3, '78': 1016, '7a': 5, '7c': 1017})
        self.assertNotIn('activation chance', s.condition(data.__getitem__, 0x76))
        data[0x7c] = 3456
        self.assertIn('Unknown operand selector 3456', s.condition(data.__getitem__, 0x76))
        self.assertNotIn('activation chance', s.condition(data.__getitem__, 0x76))
        data[0x7a] = 77
        self.assertIn('unknown comparison 77', s.condition(data.__getitem__, 0x76))
        data[0x7a] = 0
        self.assertEqual(s.condition(data.__getitem__, 0x76), 'Disabled / always passes')

    def test_neutral_stats_scaling_growth_and_unknown_are_distinct(self):
        data = values()
        self.assertEqual(s.stat_changes(data.__getitem__), [])
        data.update({0x152: 10, 0x178: .5, 0x188: 2, 0x1c4: 11, 0x1da: 20})
        changes = dict(s.stat_changes(data.__getitem__))
        self.assertEqual(changes[0x152], 'Hit +10 flat points')
        self.assertIn('Critical avoid ×0.5 (50%)', changes[0x178])
        self.assertIn('Speed +2 flat points', changes[0x188])
        self.assertIn('purpose unknown', changes[0x1c4])
        self.assertIn('inferred; not gameplay-verified', changes[0x1da])
        self.assertIn('1 is neutral', s.stat_text(0x198, 1))

    def test_unknown_codes_and_event_lifetime_never_become_turns(self):
        data = values(fa=222, **{'100': [90], '120': [3, 255]})
        self.assertEqual(s.effect(data.__getitem__), 'Unknown effect operation 222 · raw parameters [90]')
        text = s.value_hint(0x120, data[0x120], data.__getitem__)
        self.assertIn('own-phase expiry', text)
        self.assertIn('Unknown expiry event 255', text)
        self.assertIn('not turn counts', text)
        self.assertIn('not a universal number of turns', s.value_hint(0x130, 1, data.__getitem__))
        self.assertIn('not the final stat cap', s.value_hint(0x119, 5, data.__getitem__))

    def test_reading_does_not_mutate_values_and_keeps_alternate_links_separate(self):
        data = values(fa=25, **{'100': [90], '1f0': ['SID_HELPER'], '220': 'SID_BURST', '2b8': 'SID_UPGRADE'})
        before = copy.deepcopy(data)
        s.effect(data.__getitem__)
        s.stat_changes(data.__getitem__)
        for start in (0x76, 0x7e):
            s.condition(data.__getitem__, start)
        links = list(s.linked_ids(data.__getitem__))
        self.assertEqual([offset for offset, _, _ in links], [0x1f0, 0x220, 0x2b8])
        self.assertIn('not always active', links[1][1])
        self.assertEqual(data, before)


if __name__ == '__main__':
    unittest.main()
