"""Offline smoke test: run every member of every custom team package against a fake task.

Runs each package member's perform() (and the builtin class of the same
character, as a baseline) under scripted scenarios and fails on unexpected
exceptions, unbounded loops, double switches and keys or buttons left held.
A failure the builtin class also shows in the same run is reported as
"harness or builtin", not as a package bug.

    .venv/Scripts/python.exe -u run_test.py tests/TestCustomTeamSmoke.py
    .venv/Scripts/python.exe -m pytest tests/TestCustomTeamSmoke.py

Set OKWW_SMOKE_STRICT_BUILTIN=1 to make builtin baseline failures fail too.
"""

import os
import sys
import unittest
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.char.CustomCharLoader import _load_team_char_class_from_file, normalize_team  # noqa: E402
from tests.harness_fake_combat import (  # noqa: E402
    check_switch_priorities, char_info, default_scenarios, run_perform,
)

TEAM_ROOT = REPO_ROOT / 'configs' / 'custom_teams'
BUILTIN_CHARS = ('Hsin', 'Suoming', 'Lily', 'Aemeath', 'Linnai', 'Mornye', 'Denia', 'ShoreKeeper',
                 'Hiyuki', 'Suisui', 'Chisa', 'YangYangSp')
SCENARIOS = default_scenarios()
INTROS = (False, True)
BROWSERS = (False, True)
STRICT_BUILTIN = os.environ.get('OKWW_SMOKE_STRICT_BUILTIN') == '1'


@dataclass
class TeamUnderTest:
    key: str
    names: tuple
    builtin_classes: list
    custom_classes: list = field(default_factory=list)


def discover_teams(root=TEAM_ROOT):
    """Return (teams, skipped) from the team folders; half written folders are skipped."""
    teams, skipped = [], []
    try:
        folders = sorted(root.iterdir()) if root.is_dir() else []
    except OSError as e:
        return [], [(str(root), f'unreadable: {e}')]
    for folder in folders:
        if not folder.is_dir() or folder.name.startswith(('.', '_')) or '.' in folder.name:
            continue
        try:
            names = normalize_team(folder.name.split('__'))
        except ValueError:
            skipped.append((folder.name, 'not a 3 character team folder'))
            continue
        missing = [f'{name}.py' for name in names if not (folder / f'{name}.py').is_file()]
        if missing:
            skipped.append((folder.name, f'missing {", ".join(missing)}'))
            continue
        try:
            builtin_classes = [char_info(name)['cls'] for name in names]
        except KeyError as e:
            skipped.append((folder.name, f'unknown character {e.args[0]}'))
            continue
        try:
            custom_classes = [_load_team_char_class_from_file(cls, names, folder / f'{cls.__name__}.py')
                              for cls in builtin_classes]
        except BaseException as e:  # a half written file can raise anything at import
            skipped.append((folder.name, f'load failed: {type(e).__name__}: {e}'))
            continue
        teams.append(TeamUnderTest(folder.name, names, builtin_classes, custom_classes))
    return teams, skipped


def baseline_compositions(teams):
    """Team compositions for the builtin baseline: every team plus fillers for the 12."""
    compositions = {team.names for team in teams}
    covered = {name for names in compositions for name in names}
    for index, name in enumerate(BUILTIN_CHARS):
        if name not in covered:
            fillers = [other for other in BUILTIN_CHARS if other != name][index % 9:index % 9 + 2]
            names = normalize_team([name, *fillers])
            compositions.add(names)
            covered.update(names)
    return sorted(compositions)


def _case_label(names, member, scenario, has_intro):
    return f'{"__".join(names)}:{names[member]} {scenario.label} intro={has_intro}'


class TestCustomTeamSmoke(unittest.TestCase):
    teams = []
    skipped = []
    builtin_cache = {}
    report = {}
    harness_or_builtin = []
    warnings = []
    missing_attrs = set()

    @classmethod
    def setUpClass(cls):
        cls.teams, cls.skipped = discover_teams()
        cls.builtin_cache = {}
        cls.report = {}
        cls.harness_or_builtin = []
        cls.warnings = []
        cls.missing_attrs = set()

    @classmethod
    def tearDownClass(cls):
        print(cls.summary(), file=sys.stderr)

    @classmethod
    def builtin_result(cls, names, member, scenario, has_intro):
        key = (names, member, scenario.label, has_intro)
        if key not in cls.builtin_cache:
            classes = [char_info(name)['cls'] for name in names]
            cls.builtin_cache[key] = run_perform(classes, member, scenario, has_intro)
        return cls.builtin_cache[key]

    @classmethod
    def builtin_signatures(cls, names, member, scenario, has_intro):
        """Failure kinds of the builtin class in the same run, and in any run of the same mode.

        Random detection streams diverge as soon as custom code makes a different
        call, so the same scenario name is not the same world; the mode family is
        the fairer comparison.
        """
        same = set(cls.builtin_result(names, member, scenario, has_intro).signature())
        family = set(same)
        for base in SCENARIOS:
            if base.mode != scenario.mode:
                continue
            for is_browser in BROWSERS:
                for intro in INTROS:
                    family.update(cls.builtin_result(names, member, base.with_browser(is_browser), intro).signature())
        return same, family

    def iter_cases(self, names):
        for member in range(3):
            for base in SCENARIOS:
                for is_browser in BROWSERS:
                    scenario = base.with_browser(is_browser)
                    for has_intro in INTROS:
                        yield member, scenario, has_intro

    def test_builtin_baseline(self):
        compositions = baseline_compositions(self.teams)
        failures = []
        for names in compositions:
            for member, scenario, has_intro in self.iter_cases(names):
                result = self.builtin_result(names, member, scenario, has_intro)
                self.missing_attrs.update(result.missing_attrs)
                if result.problems():
                    failures.append(f'{_case_label(names, member, scenario, has_intro)}: '
                                    f'{result.problems()}')
        if failures and STRICT_BUILTIN:
            self.fail('builtin baseline failures (harness or builtin):\n' + '\n'.join(failures))

    def test_switch_priorities(self):
        cases = [('builtin', names, [char_info(name)['cls'] for name in names])
                 for names in baseline_compositions(self.teams)]
        cases += [('custom', team.names, team.custom_classes) for team in self.teams]
        for kind, names, classes in cases:
            for is_browser in BROWSERS:
                with self.subTest(kind=kind, team='__'.join(names), is_browser=is_browser):
                    problems = check_switch_priorities(classes, is_browser)
                    self.assertEqual(problems, [], '\n'.join(problems))

    def test_custom_packages(self):
        if not self.teams:
            self.skipTest(f'no complete custom team package under {TEAM_ROOT}')
        for team in self.teams:
            for member, scenario, has_intro in self.iter_cases(team.names):
                name = team.names[member]
                row = self.report.setdefault((team.key, name), {'runs': 0, 'fail': [], 'shared': [], 'warn': 0})
                row['runs'] += 1
                with self.subTest(team=team.key, member=name, scenario=scenario.label, has_intro=has_intro):
                    result = run_perform(team.custom_classes, member, scenario, has_intro)
                    self.missing_attrs.update(result.missing_attrs)
                    label = _case_label(team.names, member, scenario, has_intro)
                    if result.warnings():
                        row['warn'] += 1
                        self.warnings.append(f'{label}: perform returned without switch_next_char')
                    problems = result.problems()
                    if not problems:
                        continue
                    _, builtin_kinds = self.builtin_signatures(team.names, member, scenario, has_intro)
                    pairs = list(zip(problems, result.signature_list()))
                    own = [problem for problem, sig in pairs if sig not in builtin_kinds]
                    shared = [problem for problem, sig in pairs if sig in builtin_kinds]
                    if shared:
                        row['shared'].append(f'{scenario.label} intro={has_intro}')
                        self.harness_or_builtin.append(f'{label}: {shared}')
                    if own:
                        row['fail'].append(f'{scenario.label} intro={has_intro}: {own[0][0]}: {own[0][1]}')
                        self.fail(f'[package] {label}: {own}\n{result.trace}')

    @classmethod
    def summary(cls):
        lines = ['', '=== custom team smoke summary ===']
        if cls.skipped:
            lines.append('skipped teams:')
            lines += [f'  {name}: {reason}' for name, reason in cls.skipped]
        if cls.report:
            lines.append('team x member (runs, package failures, harness-or-builtin, no-switch warnings):')
            for (team, member), row in sorted(cls.report.items()):
                status = 'FAIL' if row['fail'] else 'pass'
                lines.append(f'  {team:<34} {member:<12} {status} runs={row["runs"]} '
                             f'fail={len(row["fail"])} shared={len(row["shared"])} warn={row["warn"]}')
                if row['fail']:
                    lines.append(f'      first: {row["fail"][0]}')
        grouped = {}
        for (names, member, label, has_intro), result in sorted(cls.builtin_cache.items(), key=str):
            for problem, sig in zip(result.problems(), result.signature_list()):
                entry = grouped.setdefault((names[member], sig), [0, f'{"__".join(names)} {label} '
                                                                       f'intro={has_intro}: {problem[1]}'])
                entry[0] += 1
        if grouped:
            lines.append('builtin baseline failures (harness or builtin), by character and kind:')
            for (name, sig), (count, example) in sorted(grouped.items()):
                lines.append(f'  {name:<12} {sig:<18} x{count}  e.g. {example}')
        if cls.harness_or_builtin:
            lines.append(f'package failures also seen on builtin (not counted as package bugs): '
                         f'{len(cls.harness_or_builtin)}')
            lines += [f'  {line}' for line in cls.harness_or_builtin[:20]]
        if cls.warnings:
            lines.append(f'no-switch warnings: {len(cls.warnings)} (first: {cls.warnings[0]})')
        if cls.missing_attrs:
            lines.append(f'task attributes the fake lacks: {sorted(cls.missing_attrs)}')
        return '\n'.join(lines)


class TestSmokeHarnessSelfCheck(unittest.TestCase):
    """The harness must catch each defect class it claims to catch."""

    @staticmethod
    def run_bad(do_perform, **kwargs):
        from src.char.Chisa import Chisa
        from src.char.Denia import Denia
        from src.char.ShoreKeeper import ShoreKeeper
        from tests.harness_fake_combat import Scenario
        bad = type('Denia', (Denia,), {'do_perform': do_perform})
        return run_perform([bad, Chisa, ShoreKeeper], 0, Scenario('all_negative', 'negative'), **kwargs)

    def test_missing_task_attribute_is_an_exception(self):
        result = self.run_bad(lambda self: self.task.find_onee('x'))
        self.assertEqual(result.signature(), ('exception:AttributeError',))
        self.assertIn('find_onee', result.missing_attrs)

    def test_unbounded_loop_hits_sim_budget(self):
        def loop(self):
            while not self.task.find_one('never'):
                self.click()
        self.assertEqual(self.run_bad(loop).signature(), ('sim_timeout',))

    def test_loop_without_calls_hits_wall_budget(self):
        def spin(self):
            while True:
                pass
        self.assertEqual(self.run_bad(spin, wall_budget=0.5).signature(), ('wall_timeout',))

    def test_double_switch_and_held_key(self):
        def double(self):
            self.task.send_key_down('e')
            self.switch_next_char()
            self.switch_next_char()
        self.assertEqual(self.run_bad(double).signature(), ('multi_switch', 'unbalanced_hold'))

    def test_return_without_switch_is_a_warning(self):
        result = self.run_bad(lambda self: None)
        self.assertEqual(result.problems(), [])
        self.assertEqual([kind for kind, _ in result.warnings()], ['no_switch'])

    def test_combat_end_is_control_flow(self):
        def fight(self):
            self.task.raise_not_in_combat('done')
        self.assertEqual(self.run_bad(fight).outcome, 'control_flow')


if __name__ == '__main__':
    unittest.main()
