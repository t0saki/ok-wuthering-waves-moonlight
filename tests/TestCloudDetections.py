"""Measure rotation-level sensing primitives on the cloud (browser) screenshots.

Values that are obvious from the image are asserted; everything else is only
measured and printed as a table when the class finishes. Thresholds and
source code are intentionally untouched: known-bad readings are marked with
expectedFailure so the suite stays green while the problem stays visible.

Run: .venv/Scripts/python.exe -u run_test.py tests/TestCloudDetections.py
"""
import unittest
from copy import deepcopy
from unittest.mock import patch

from config import config
from ok.test.TaskTestCase import TaskTestCase
from src.char.BaseChar import BaseChar
from src.char.CharFactory import get_char_by_pos
from src.combat.CombatCheck import CLOUD_LOCK_SEARCH_BOX
from src.task.AutoCombatTask import AutoCombatTask
from src.task.BaseCombatTask import binarize_for_matching

IMAGE_DIR = 'tests/images/'
CLOUD_COMBAT_IMAGES = [
    'cloud_game_combat.png',
    'cloud_combat_long_action.png',
    'cloud_combat_low_health.png',
    'cloud_target_locked.png',
    'cloud_target_unlocked.png',
    'cloud_world_unlocked.png',
]

# Ground truth read from the screenshots by eye. None means "not obvious", so it is
# measured but not asserted.
# current: 0-based slot of the on-field character (the portrait without a number).
# con_full: teammate portraits show the intro ring only when concerto is full.
# liberation: R icon with a closed coloured ring; a partial ring or a number means not ready.
# long: the long action bar (extra attack icons left of E) is visible.
TRUTH = {
    'cloud_game_combat.png': dict(in_team=True, current=2, count=3, has_target=None, con_full=False,
                                  cd=(0, 0, 0), resonance=True, echo=True, liberation=True,
                                  long=False, health_bar=True),
    'cloud_combat_long_action.png': dict(in_team=True, current=2, count=3, has_target=None, con_full=False,
                                         cd=(5.7, 0, 14.5), resonance=False, echo=True, liberation=False,
                                         long=True, health_bar=True),
    'cloud_combat_low_health.png': dict(in_team=True, current=2, count=3, has_target=None, con_full=True,
                                        cd=(0, 0, 0), resonance=True, echo=True, liberation=False,
                                        long=True, health_bar=True),
    'cloud_target_locked.png': dict(in_team=True, current=0, count=3, has_target=True, con_full=False,
                                    cd=(0, 0, 0), resonance=True, echo=True, liberation=True,
                                    long=False, health_bar=True),
    'cloud_target_unlocked.png': dict(in_team=True, current=0, count=3, has_target=False, con_full=False,
                                      cd=(0, 0, 0), resonance=True, echo=True, liberation=True,
                                      long=False, health_bar=True),
    'cloud_world_unlocked.png': dict(in_team=True, current=2, count=3, has_target=False, con_full=False,
                                     cd=(0, 0, 0), resonance=True, echo=True, liberation=True,
                                     long=False, health_bar=False),
}

# Frames that show the same party, so character identification must agree.
SAME_PARTY = [
    ('cloud_combat_long_action.png', 'cloud_combat_low_health.png', 'cloud_world_unlocked.png'),
    ('cloud_target_locked.png', 'cloud_target_unlocked.png'),
]


def _score(box):
    return None if box is None else round(float(box.confidence), 3)


def _fmt(value):
    if isinstance(value, float):
        return f'{value:.3f}'
    if isinstance(value, (list, tuple)):
        return ','.join(_fmt(v) for v in value)
    return str(value)


class TestCloudDetections(TaskTestCase):
    task_class = AutoCombatTask
    config = deepcopy(config)
    measured = {}

    @classmethod
    def tearDownClass(cls):
        cls._print_table()
        super().tearDownClass()

    # ---------- measurement ----------

    def _best(self, name, **kwargs):
        # Same search as the primitive but with a near-zero threshold to expose the raw score.
        return _score(self.task.find_one(name, threshold=0.01, **kwargs))

    def measure(self, filename):
        if filename in self.measured:
            return self.measured[filename]
        task = self.task
        m = {}
        with patch.object(task, 'is_browser', return_value=True), \
                patch('src.task.BaseCombatTask.apply_team_char_classes', lambda _task, chars: chars):
            task.do_reset_to_false()
            self.set_image(IMAGE_DIR + filename)
            in_team, current, count = task.in_team()
            m['in_team'] = (in_team, current, count)
            m['char_text_scores'] = [self._best(f'char_{i}_text') for i in (1, 2, 3)]

            if in_team:
                task.load_chars()
                chars = task.chars
            else:
                chars = [get_char_by_pos(task, task.get_box_by_name(f'box_char_{i + 1}'), i, None)
                         for i in range(3)]
                if 0 <= current < 3:
                    chars[current].is_current_char = True
            m['chars'] = [f'{c}({c.confidence:.3f})' if c else 'None' for c in chars]
            m['char_classes'] = tuple(str(c) for c in chars)
            char = next((c for c in chars if c and c.is_current_char), None)
            m['current_char'] = str(char)

            m['has_target'] = bool(task.has_target())
            m['cloud_has_target'] = bool(task.cloud_has_target())
            gold = task.cloud_lock_icon_gold_ratio()
            m['lock_gold_ratio'] = None if gold is None else round(gold, 4)
            has_name, no_name = task.get_target_names()
            lock_box = task.box_of_screen(*CLOUD_LOCK_SEARCH_BOX)
            m['lock_icon_scores'] = tuple(
                _score(task.find_best_match_in_box(lock_box, [name], threshold=0.01)) for name in (has_name, no_name))
            with patch.object(task, '_in_combat', True):
                m['has_health_bar'] = bool(task.has_health_bar())

            if char is not None:
                m['con'] = round(float(char.get_current_con()), 3)
                m['con_full'] = bool(char.is_con_full())
                m['forte_full_base'] = bool(BaseChar.is_forte_full(char))
                m['forte_full_char'] = bool(char.is_forte_full())
                m['mouse_forte'] = _score(task.find_mouse_forte())
                m['mouse_forte_raw'] = self._best('mouse_forte', horizontal_variance=0.025,
                                                  vertical_variance=0.015,
                                                  frame_processor=binarize_for_matching)
                m['e_forte'] = _score(task.find_e_forte())
                m['e_forte_raw'] = self._best('e_forte', horizontal_variance=0.025,
                                              frame_processor=lambda img: binarize_for_matching(img, 220))
                task.scene.cd_refreshed = False
                task.refresh_cd()
                cds = task.cds.get(char.index, {})
                m['cd_ocr'] = tuple(round(float(cds.get(k, 0)), 1) for k in ('resonance', 'echo', 'liberation'))
                m['highlight'] = tuple(task.box_highlighted(k) for k in ('resonance', 'echo', 'liberation'))
                m['resonance_available'] = bool(char.resonance_available())
                m['echo_available'] = bool(char.echo_available())
                m['liberation_available'] = bool(char.liberation_available())
                m['long_action'] = _score(char.has_long_action())
                m['long_action2'] = _score(char.has_long_action2())
                m['short_action'] = _score(char.has_short_action())
            task.do_reset_to_false()
        self.measured[filename] = m
        return m

    @classmethod
    def _print_table(cls):
        if not cls.measured:
            return
        files = [f for f in CLOUD_COMBAT_IMAGES if f in cls.measured]
        keys = []
        for f in files:
            for k in cls.measured[f]:
                if k not in keys:
                    keys.append(k)
        short = [f.replace('cloud_', '').replace('.png', '') for f in files]
        rows = [[k] + [_fmt(cls.measured[f].get(k, '-')) for f in files] for k in keys]
        header = ['primitive'] + short
        widths = [max(len(str(r[i])) for r in rows + [header]) for i in range(len(header))]
        line = ' | '.join(h.ljust(w) for h, w in zip(header, widths))
        out = ['', 'Cloud detection measurements (is_browser=True)', line, '-' * len(line)]
        for r in rows:
            out.append(' | '.join(str(c).ljust(w) for c, w in zip(r, widths)))
        print('\n'.join(out), flush=True)

    # ---------- tests ----------

    def _check(self, key, measured_key, transform=lambda v: v):
        for filename in CLOUD_COMBAT_IMAGES:
            expected = TRUTH[filename].get(key)
            if expected is None:
                continue
            with self.subTest(filename=filename):
                self.assertEqual(expected, transform(self.measure(filename)[measured_key]))

    def test_measure_all(self):
        for filename in CLOUD_COMBAT_IMAGES:
            with self.subTest(filename=filename):
                self.assertTrue(self.measure(filename))

    def test_in_team(self):
        for filename in CLOUD_COMBAT_IMAGES:
            truth = TRUTH[filename]
            with self.subTest(filename=filename):
                self.assertEqual((truth['in_team'], truth['current'], truth['count']),
                                 self.measure(filename)['in_team'])

    def test_char_identification_is_consistent_across_frames(self):
        for group in SAME_PARTY:
            with self.subTest(group=group):
                classes = {self.measure(f)['char_classes'] for f in group}
                self.assertEqual(1, len(classes), classes)
                self.assertNotIn('BaseChar', next(iter(classes)))

    def test_has_target(self):
        self._check('has_target', 'has_target')

    def test_health_bar(self):
        self._check('health_bar', 'has_health_bar')

    def test_con_full(self):
        self._check('con_full', 'con_full')

    def test_cd_ocr(self):
        self._check('cd', 'cd_ocr')

    def test_resonance_available(self):
        self._check('resonance', 'resonance_available')

    def test_echo_available(self):
        self._check('echo', 'echo_available')

    def test_liberation_available(self):
        self._check('liberation', 'liberation_available')

    def test_long_action_either_detector(self):
        # Character code checks has_long_action() or has_long_action2(); either may fire.
        for filename in CLOUD_COMBAT_IMAGES:
            with self.subTest(filename=filename):
                m = self.measure(filename)
                found = m['long_action'] is not None or m['long_action2'] is not None
                self.assertEqual(TRUTH[filename]['long'], found)

    @unittest.expectedFailure
    def test_has_long_action_v1_on_cloud(self):
        # Measured: box_target_enemy_long never matches on cloud frames (None on both
        # long-action screenshots); only has_long_action2 (target_box_long2) fires.
        for filename in CLOUD_COMBAT_IMAGES:
            with self.subTest(filename=filename):
                found = self.measure(filename)['long_action'] is not None
                self.assertEqual(TRUTH[filename]['long'], found)


if __name__ == '__main__':
    unittest.main()
