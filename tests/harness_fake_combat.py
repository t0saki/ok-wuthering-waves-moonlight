"""Offline harness that runs character ``perform()`` against a scripted fake task.

No game, no capture, no real sleeping. A fake clock replaces ``time.time``,
``time.sleep``, ``time.monotonic`` and ``time.perf_counter`` while a perform
runs, and every fake task call moves it forward a little so loops that only
poll time still make progress. Detection results come from a ``Scenario``.

Used by tests/TestCustomTeamSmoke.py; reusable by other offline tests.
"""

import ctypes
import logging
import numbers
import os
import random
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from unittest.mock import patch

import numpy as np

from ok import Box
from ok.task.exceptions import WaitFailedException
from src.char.BaseChar import SwitchPriority
from src.combat.CombatCheck import CombatCheck
from src.task.BaseCombatTask import BaseCombatTask, NotInCombatException

_real_time = time.time
_real_perf_counter = time.perf_counter

DEFAULT_SIM_BUDGET = 120.0
DEFAULT_WALL_BUDGET = 5.0
# Real seconds after the wall budget before a run that will not stop is abandoned.
ABANDON_GRACE = 10.0
FRAME_TIME = 0.05
TIME_EPSILON = 0.001

# Cooldown a skill gets once its key is sent, in the random scenarios only.
SKILL_COOLDOWNS = {'resonance': 4.0, 'echo': 8.0, 'liberation': 20.0}

KEY_CONFIG = {
    'Resonance Key': 'e',
    'Echo Key': 'q',
    'Liberation Key': 'r',
    'Tool Key': 't',
    'Jump Key': 'space',
    'Dodge Key': 'shift',
}


class BudgetExceeded(BaseException):
    """Raised by the fake clock; BaseException so `except Exception` cannot swallow it."""


class SimBudgetExceeded(BudgetExceeded):
    pass


class WallBudgetExceeded(BudgetExceeded):
    pass


class FakeClock:
    """Simulated clock owned by one thread; other threads keep real time."""

    def __init__(self, start=1000.0, epsilon=TIME_EPSILON):
        self.now = float(start)
        self.epsilon = epsilon
        self.owner = threading.get_ident()
        self.armed = False
        self.sim_start = self.now
        self.sim_budget = DEFAULT_SIM_BUDGET
        self.wall_start = 0.0
        self.wall_budget = DEFAULT_WALL_BUDGET
        self.exceeded = None
        self._parked = threading.Event()

    def _mine(self):
        return threading.get_ident() == self.owner

    def check(self):
        if not self.armed:
            return
        if self.now - self.sim_start > self.sim_budget:
            self._overrun('sim', SimBudgetExceeded(f'simulated time budget {self.sim_budget}s exceeded'))
        if _real_perf_counter() - self.wall_start > self.wall_budget:
            self._overrun('wall', WallBudgetExceeded(f'wall clock budget {self.wall_budget}s exceeded'))

    def _overrun(self, kind, exc):
        self.exceeded = self.exceeded or kind
        raise exc

    def park(self):
        self._parked.set()

    def _wait_if_parked(self):
        if self._parked.is_set() and self._mine():
            threading.Event().wait()

    def tick(self):
        self._wait_if_parked()
        self.now += self.epsilon
        self.check()

    def time(self):
        if not self._mine():
            return _real_time()
        self.tick()
        return self.now

    def perf_counter(self):
        if not self._mine():
            return _real_perf_counter()
        return self.time()

    def advance(self, duration):
        self._wait_if_parked()
        self.now += max(0.0, float(duration or 0))
        self.check()

    def sleep(self, duration):
        if self._mine():
            self.advance(duration)

    def arm(self, sim_budget=DEFAULT_SIM_BUDGET, wall_budget=DEFAULT_WALL_BUDGET):
        self.sim_start = self.now
        self.sim_budget = sim_budget
        self.wall_start = _real_perf_counter()
        self.wall_budget = wall_budget
        self.exceeded = None
        self.armed = True

    def disarm(self):
        self.armed = False

    def patched(self):
        """Patch the time module functions for the duration of a with block."""
        stack = _PatchStack([
            patch.object(time, 'time', self.time),
            patch.object(time, 'sleep', self.sleep),
            patch.object(time, 'monotonic', self.time),
            patch.object(time, 'perf_counter', self.perf_counter),
        ])
        return stack


class _PatchStack:
    def __init__(self, patches):
        self.patches = patches

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self.patches):
            p.stop()
        return False


class _Watchdog:
    """Injects WallBudgetExceeded into a pure Python loop that never calls the fake."""

    def __init__(self, budget):
        self.budget = budget
        self.thread_id = threading.get_ident()
        self.lock = threading.Lock()
        self.active = False
        self.fired = False
        self.timer = None

    MAX_FIRES = 400
    REFIRE_INTERVAL = 0.02

    def _fire(self):
        with self.lock:
            if not self.active:
                return
            self.fired += 1
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.thread_id),
                                                       ctypes.py_object(WallBudgetExceeded))
            # Code that swallows BaseException inside its loop needs a hit outside the try.
            if self.fired < self.MAX_FIRES:
                self._schedule(self.REFIRE_INTERVAL)

    def _schedule(self, delay):
        self.timer = threading.Timer(delay, self._fire)
        self.timer.daemon = True
        self.timer.start()

    def start(self):
        self.active = True
        self.fired = 0
        # Leave the clock check the first chance; this only catches loops without calls.
        self._schedule(self.budget + 1.0)

    def stop(self):
        with self.lock:
            self.active = False
            if self.timer:
                self.timer.cancel()
            if self.fired:
                # Clear a pending exception that has not been delivered yet.
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.thread_id), None)


@dataclass(frozen=True)
class Scenario:
    """Scripted detection mode.

    mode: 'negative' nothing detected or ready; 'positive' everything detected
    and ready; 'random' seeded flips per call; 'combat_end' random plus a
    scripted end of combat a few seconds in.
    """
    name: str
    mode: str
    seed: int = 0
    is_browser: bool = False

    def with_browser(self, is_browser):
        return Scenario(self.name, self.mode, self.seed, is_browser)

    @property
    def label(self):
        return f"{self.name}{'/cloud' if self.is_browser else '/pc'}"


def default_scenarios(random_seeds=range(5), combat_end_seeds=range(2)):
    scenarios = [Scenario('all_negative', 'negative'), Scenario('all_positive', 'positive')]
    scenarios += [Scenario(f'random_{seed}', 'random', seed) for seed in random_seeds]
    scenarios += [Scenario(f'combat_end_{seed}', 'combat_end', seed) for seed in combat_end_seeds]
    return scenarios


class Detector:
    """Answers every detection question of the fake task for one scenario run."""

    P_FIND = 0.35
    P_COLOR = 0.5
    P_READY = 0.5
    P_IN_TEAM = 0.9

    def __init__(self, scenario: Scenario, run_key=''):
        self.scenario = scenario
        self.mode = 'random' if scenario.mode == 'combat_end' else scenario.mode
        self.rng = random.Random(f'{scenario.name}|{scenario.is_browser}|{run_key}')
        # The extreme modes stay pure; random ones respect skill cooldowns.
        self.models_cooldown = self.mode == 'random'

    def find(self, name):
        if self.mode == 'negative':
            return False
        if self.mode == 'positive':
            return True
        return self.rng.random() < self.P_FIND

    def color(self, name):
        if self.mode == 'negative':
            return 0.0
        if self.mode == 'positive':
            return 1.0
        return 0.5 if self.rng.random() < self.P_COLOR else 0.0

    def cd(self, name):
        if self.mode == 'negative':
            return 10.0
        if self.mode == 'positive':
            return 0.0
        return 0.0 if self.rng.random() < self.P_READY else self.rng.uniform(0.5, 10.0)

    def in_team(self):
        if self.mode == 'random':
            return self.rng.random() < self.P_IN_TEAM
        return True

    def con(self):
        if self.mode == 'negative':
            return 0.0
        if self.mode == 'positive':
            return 1.0
        return self.rng.choice((0.0, 0.4, 0.85, 1.0))

    def flag(self, name):
        if self.mode == 'negative':
            return False
        if self.mode == 'positive':
            return True
        return self.rng.random() < 0.5

    def pick(self, names):
        return self.rng.choice(list(names))

    def combat_end_after(self):
        if self.scenario.mode != 'combat_end':
            return None
        return self.rng.uniform(0.5, 8.0)


def _call_site():
    # First frame outside this file: who pressed the key.
    frame = sys._getframe(2)
    here = os.path.normcase(__file__)
    while frame is not None and os.path.normcase(frame.f_code.co_filename) == here:
        frame = frame.f_back
    if frame is None:
        return '?'
    return f'{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} {frame.f_code.co_name}'


def _box(name=None):
    return Box(0, 0, 10, 10, confidence=0.9, name=name)


class FakeTask:
    """Strict stand-in for BaseCombatTask: unknown attributes raise AttributeError.

    Pure helpers are borrowed from the real BaseCombatTask / CombatCheck; every
    input, detection and wait goes through the fake clock and the Detector.
    """

    # Real implementations that only use other task methods, reused as is.
    available = BaseCombatTask.available
    box_highlighted = BaseCombatTask.box_highlighted
    has_cd = BaseCombatTask.has_cd
    is_con_full = BaseCombatTask.is_con_full
    find_mouse_forte = BaseCombatTask.find_mouse_forte
    find_e_forte = BaseCombatTask.find_e_forte
    get_liberation_key = BaseCombatTask.get_liberation_key
    get_echo_key = BaseCombatTask.get_echo_key
    get_resonance_key = BaseCombatTask.get_resonance_key
    get_current_char = BaseCombatTask.get_current_char
    has_char = BaseCombatTask.has_char
    has_short_action = BaseCombatTask.has_short_action
    add_freeze_duration = BaseCombatTask.add_freeze_duration
    time_elapsed_accounting_for_freeze = BaseCombatTask.time_elapsed_accounting_for_freeze
    get_target_names = CombatCheck.get_target_names

    def __init__(self, clock: FakeClock, detector: Detector, char_config=None):
        self._ready = False
        self.clock = clock
        self.detector = detector
        self.missing_attrs = set()
        self.chars = [None, None, None]
        self.current_index = 0
        self.use_liberation = True
        self.in_liberation = False
        self.skip_combat_check = False
        self.has_lavitator = detector.flag('has_lavitator')
        self.key_config = dict(KEY_CONFIG)
        self.char_config = dict(char_config or {})
        self.debug = False
        self.width = 1920
        self.height = 1080
        self.frame = np.zeros((4, 4, 3), dtype=np.uint8)
        self.combat_start = clock.now
        self.freeze_durations = []
        self.wait_scene_timeout = 10
        self.wait_until_settle_time = 0
        self.combat_end_at = None
        self.cooldowns = {}
        self._key_skills = {KEY_CONFIG['Resonance Key']: 'resonance', KEY_CONFIG['Echo Key']: 'echo',
                            KEY_CONFIG['Liberation Key']: 'liberation'}
        # Records
        self.switches = []
        self.held = {}
        self.actions = []
        self._ready = True

    def __getattr__(self, name):
        if name.startswith('__') or not self.__dict__.get('_ready'):
            raise AttributeError(name)
        self.__dict__['missing_attrs'].add(name)
        raise AttributeError(f'FakeTask has no attribute {name!r}; add it to tests/harness_fake_combat.py '
                             f'if the real task provides it')

    # ---- state helpers -------------------------------------------------
    def _record(self, action, *details):
        self.actions.append((round(self.clock.now, 3), action) + details)

    def _combat_over(self):
        if self.combat_end_at is None or self.clock.now < self.combat_end_at:
            return False
        if self.skip_combat_check:
            return False
        current = self.get_current_char(raise_exception=False)
        return not (current and current.skip_combat_check())

    def _start_cooldown(self, key):
        skill = self._key_skills.get(key)
        if skill and self.detector.models_cooldown:
            self.cooldowns[(skill, self.current_index)] = self.clock.now + SKILL_COOLDOWNS[skill]

    def _cooldown_left(self, skill, char_index=None):
        index = self.current_index if char_index is None else char_index
        return max(0.0, self.cooldowns.get((skill, index), 0.0) - self.clock.now)

    def held_inputs(self):
        return sorted(f'{name} pressed at {site}' for name, site in self.held.items() if site)

    # ---- logging / misc ------------------------------------------------
    def tr(self, message):
        return message

    def log_debug(self, *args, **kwargs):
        pass

    log_info = log_warning = log_error = info_set = screenshot = draw_boxes = log_debug

    def is_browser(self):
        return self.detector.scenario.is_browser

    def is_open_world_auto_combat(self):
        return False

    # ---- time ------------------------------------------------------------
    def next_frame(self, *args, **kwargs):
        self.clock.advance(FRAME_TIME)
        return self.frame

    def sleep(self, timeout):
        self.clock.advance(max(0.0, timeout or 0))
        if self._combat_over():
            raise NotInCombatException('scripted combat end during sleep')
        return True

    def wait_until(self, condition, time_out=0, pre_action=None, post_action=None, settle_time=-1,
                   raise_if_not_found=False):
        # Same loop shape as TaskExecutor.wait_condition, on the fake clock.
        start = self.clock.time()
        if time_out == 0:
            time_out = self.wait_scene_timeout
        settled = 0
        while True:
            if pre_action is not None:
                pre_action()
            self.next_frame()
            result = condition()
            if result:
                if settle_time == -1:
                    settle_time = self.wait_until_settle_time
                if settle_time > 0:
                    now = self.clock.time()
                    if settled > 0 and now - settled > settle_time:
                        return result
                    if settled == 0:
                        settled = now
                    continue
                return result
            settled = 0
            if post_action is not None:
                post_action()
            if self.clock.time() - start > time_out:
                break
        if raise_if_not_found:
            raise WaitFailedException()
        return None

    # ---- combat state ----------------------------------------------------
    def check_combat(self):
        self.clock.tick()
        if self._combat_over():
            raise NotInCombatException('scripted combat end')

    def raise_not_in_combat(self, message):
        raise NotInCombatException(message)

    def check_f_break(self):
        return self.detector.find('f_break')

    def f_break(self):
        if self.check_f_break():
            self.send_key('f', after_sleep=0.1)
            self.click(after_sleep=0.1)
            return True
        return None

    def in_team(self):
        self.clock.tick()
        if self.detector.in_team():
            return True, self.current_index, 3
        return False, -1, 0

    def in_team_and_world(self):
        return self.in_team()[0]

    def wait_in_team_and_world(self, time_out=10, raise_if_not_found=True, esc=False):
        success = self.wait_until(self.in_team_and_world, time_out=time_out, raise_if_not_found=raise_if_not_found)
        if success:
            self.sleep(0.5)
        return success

    def get_cd(self, box_name, char_index=None):
        self.clock.tick()
        left = self._cooldown_left(box_name, char_index)
        if left > 0:
            return left
        return self.detector.cd(f'{box_name}:{char_index}')

    def get_current_con(self):
        self.clock.tick()
        return self.detector.con()

    def switch_next_char(self, current_char, post_action=None, free_intro=False, target_low_con=False):
        # Records the call; the real selector is not run.
        self._record('switch_next_char', str(current_char), free_intro)
        self.switches.append((self.clock.now, current_char, free_intro, target_low_con))
        current_char.switch_out(con_full=free_intro)
        count = len(self.chars)
        next_char = self.chars[(current_char.index + 1) % count] if count else None
        if next_char is not None:
            next_char.is_current_char = True
            next_char.has_intro = bool(free_intro)
            next_char.last_switch_in_time = self.clock.now
            self.current_index = next_char.index
        if post_action:
            post_action(next_char, free_intro)

    # ---- detection -------------------------------------------------------
    def find_one(self, feature_name=None, *args, **kwargs):
        self.clock.tick()
        if self.detector.find(feature_name):
            return _box(feature_name)
        return None

    def find_best_match_in_box(self, box, to_find, threshold=0, *args, **kwargs):
        self.clock.tick()
        names = list(to_find)
        if names and self.detector.find(f'best:{names[0]}'):
            return _box(self.detector.pick(names))
        return None

    def calculate_color_percentage(self, color, box):
        self.clock.tick()
        name = getattr(box, 'name', None) or ''
        if name.startswith('box_') and self._cooldown_left(name[4:]) > 0:
            return 0.0
        return self.detector.color(name)

    def get_box_by_name(self, name):
        return _box(name)

    def box_of_screen_scaled(self, *args, name=None, **kwargs):
        return _box(name)

    def box_of_screen(self, *args, name=None, **kwargs):
        return _box(name)

    # ---- input -----------------------------------------------------------
    def click(self, *args, down_time=0.01, after_sleep=0, key='left', **kwargs):
        self._record('click', key)
        self.clock.advance(down_time)
        if after_sleep > 0:
            self.sleep(after_sleep)
        return True

    def middle_click(self, *args, down_time=0.01, after_sleep=0, **kwargs):
        return self.click(down_time=down_time, after_sleep=after_sleep, key='middle')

    def send_key(self, key, down_time=0.02, interval=-1, after_sleep=0):
        self._record('send_key', key)
        self._start_cooldown(key)
        self.clock.advance(down_time)
        if after_sleep > 0:
            self.sleep(after_sleep)
        return True

    def send_key_down(self, key, after_sleep=0):
        self._record('send_key_down', key)
        self.held[f'key:{key}'] = _call_site()
        self._start_cooldown(key)
        self.clock.tick()
        if after_sleep > 0:
            self.sleep(after_sleep)

    def send_key_up(self, key, after_sleep=0):
        self._record('send_key_up', key)
        self.held[f'key:{key}'] = None
        self.clock.tick()
        if after_sleep > 0:
            self.sleep(after_sleep)

    def mouse_down(self, *args, key='left', **kwargs):
        self._record('mouse_down', key)
        self.held[f'mouse:{key}'] = _call_site()
        self.clock.tick()

    def mouse_up(self, *args, key='left', **kwargs):
        self._record('mouse_up', key)
        self.held[f'mouse:{key}'] = None
        self.clock.tick()

    def jump(self, after_sleep=0.01):
        self.send_key(self.key_config.get('Jump Key'), after_sleep=after_sleep)


def char_info(class_name):
    """Registration info of a builtin character class name from CharFactory."""
    from src.char.CharFactory import char_dict
    for info in char_dict.values():
        if info['cls'].__name__ == class_name:
            return info
    raise KeyError(class_name)


def _char_info_for_class(cls):
    # Team code keeps the builtin class name; test doubles may subclass it instead.
    for klass in cls.__mro__:
        try:
            return char_info(klass.__name__)
        except KeyError:
            continue
    raise KeyError(cls.__name__)


def build_party(task, classes):
    """Construct the 3 characters the way CharFactory does and put them on the task."""
    chars = []
    for index, cls in enumerate(classes):
        info = _char_info_for_class(cls)
        char = cls(task, index, char_name=info['canonical_name'], confidence=1,
                   ring_index=info.get('ring_index', -1), char_type=info.get('char_type'),
                   buff_time=info.get('buff_time'))
        char.target_box_short_combat_check = info.get('target_box_short_combat_check', False)
        chars.append(char)
    task.chars = chars
    return chars


def scenario_char_config(scenario: Scenario):
    # Odd seeds exercise the DPS builds of Chisa/Suoming.
    dps = scenario.mode in ('random', 'combat_end') and scenario.seed % 2 == 1
    return {'Chisa DPS': dps, 'Suoming DPS': dps}


@dataclass
class PerformResult:
    outcome: str  # ok | control_flow | exception | sim_timeout | wall_timeout
    switches: int = 0
    held: list = field(default_factory=list)
    sim_elapsed: float = 0.0
    error: str = ''
    trace: str = ''
    missing_attrs: tuple = ()

    @property
    def returned(self):
        return self.outcome == 'ok'

    def problems(self):
        """Hard failures: (kind, detail) pairs."""
        issues = []
        if self.outcome == 'exception':
            issues.append(('exception', self.error))
        elif self.outcome in ('sim_timeout', 'wall_timeout'):
            issues.append((self.outcome, self.error))
        if self.switches > 1:
            issues.append(('multi_switch', f'switch_next_char called {self.switches} times'))
        if self.held and self.outcome not in ('sim_timeout', 'wall_timeout'):
            # A budget exception interrupts holds by itself; only judge finished runs.
            issues.append(('unbalanced_hold', f'still held after perform: {self.held}'))
        return issues

    def warnings(self):
        if self.returned and self.switches == 0:
            return [('no_switch', 'perform returned without switch_next_char')]
        return []

    def signature_list(self):
        """One comparable identity per problem, aligned with problems()."""
        kinds = []
        for kind, detail in self.problems():
            if kind == 'exception':
                kinds.append(f'exception:{detail.split(":", 1)[0]}')
            else:
                kinds.append(kind)
        return kinds

    def signature(self):
        return tuple(sorted(self.signature_list()))


def _new_run(classes, scenario, run_key):
    clock = FakeClock()
    detector = Detector(scenario, run_key)
    task = FakeTask(clock, detector, scenario_char_config(scenario))
    return clock, detector, task


def run_perform(classes, member_index, scenario: Scenario, has_intro=False,
                sim_budget=DEFAULT_SIM_BUDGET, wall_budget=DEFAULT_WALL_BUDGET):
    """Run chars[member_index].perform() once in a worker thread and classify the outcome."""
    run_key = f'{"/".join(c.__name__ for c in classes)}|{member_index}|{has_intro}'
    clock, detector, task = _new_run(classes, scenario, run_key)
    outcome = {}
    done = threading.Event()

    def worker():
        clock.owner = threading.get_ident()
        watchdog = _Watchdog(wall_budget)
        try:
            chars = build_party(task, classes)
            char = chars[member_index]
            task.current_index = member_index
            char.is_current_char = True
            char.has_intro = has_intro
            end_after = detector.combat_end_after()
            if end_after is not None:
                task.combat_end_at = clock.now + end_after
            clock.arm(sim_budget, wall_budget)
            watchdog.start()
            try:
                char.perform()
            finally:
                watchdog.stop()
                clock.disarm()
            outcome['outcome'] = 'ok'
        except NotInCombatException as e:
            outcome.update(outcome='control_flow', error=f'{type(e).__name__}: {e}')
        except BudgetExceeded as e:
            outcome.update(outcome='sim_timeout' if isinstance(e, SimBudgetExceeded) else 'wall_timeout',
                           error=f'{type(e).__name__}: {e}', trace=_short_trace(e))
        except Exception as e:
            outcome.update(outcome='exception', error=f'{type(e).__name__}: {e}', trace=_short_trace(e))
        finally:
            done.set()

    previous_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    start = clock.now
    try:
        with clock.patched():
            thread = threading.Thread(target=worker, name='fake-combat-perform', daemon=True)
            thread.start()
            finished = done.wait(wall_budget + ABANDON_GRACE)
            if not finished:
                # Swallows even the watchdog: park the thread at its next fake call.
                clock.park()
    finally:
        logging.disable(previous_disable)
    if finished:
        result = PerformResult(outcome.get('outcome', 'exception'), error=outcome.get('error', ''),
                               trace=outcome.get('trace', ''))
    else:
        result = PerformResult('wall_timeout', error='perform never stopped (budget exceptions swallowed); '
                                                     'worker thread parked')
    if result.outcome in ('ok', 'control_flow', 'exception') and clock.exceeded:
        # Code swallowed the budget exception and kept going.
        result.outcome = 'sim_timeout' if clock.exceeded == 'sim' else 'wall_timeout'
        result.error = result.error or f'{clock.exceeded} budget exceeded (exception swallowed)'
    result.switches = len(task.switches)
    result.held = task.held_inputs()
    result.sim_elapsed = clock.now - start
    result.missing_attrs = tuple(sorted(task.missing_attrs))
    return result


def _short_trace(exc, limit=6):
    lines = traceback.format_exception(type(exc), exc, exc.__traceback__)
    return ''.join(lines[-limit:])


def check_switch_priorities(classes, is_browser=False):
    """Return a list of problems with get_switch_priority on a fresh party."""
    scenario = Scenario('all_negative', 'negative', is_browser=is_browser)
    clock, detector, task = _new_run(classes, scenario, 'priority')
    problems = []
    previous_disable = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with clock.patched():
            chars = build_party(task, classes)
            for current in chars:
                task.current_index = current.index
                for char in chars:
                    char.is_current_char = char is current
                for has_intro in (False, True):
                    best = None
                    for char in chars:
                        if char is current:
                            continue
                        try:
                            priority = char.get_switch_priority(current_char=current, has_intro=has_intro,
                                                                target_low_con=False)
                        except Exception as e:
                            problems.append(f'{char}.get_switch_priority({current}, has_intro={has_intro}) '
                                            f'raised {type(e).__name__}: {e}')
                            continue
                        if isinstance(priority, bool) or not isinstance(priority, numbers.Integral):
                            problems.append(f'{char}.get_switch_priority({current}, has_intro={has_intro}) '
                                            f'returned {priority!r}, not an int')
                            continue
                        best = priority if best is None else max(best, priority)
                    if best is not None and best <= SwitchPriority.NO:
                        problems.append(f'no teammate of {current} is switchable (has_intro={has_intro}, '
                                        f'best priority {int(best)})')
    finally:
        logging.disable(previous_disable)
    return problems
