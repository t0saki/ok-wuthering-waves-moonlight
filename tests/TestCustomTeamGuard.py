import re
import tempfile
import unittest

from ok.util.config import Config
from src.Labels import Labels
from src.char.BaseChar import BaseChar
from src.char.CharFactory import apply_team_char_classes
from src.char.Chixia import Chixia
from src.char.CustomCharLoader import (
    clear_custom_char_cache, clear_team_char_cache, create_custom_team, get_team_char_file,
    is_guarded_team_char, is_team_char_class_broken, save_team_char_code,
)
from src.char.Mortefi import Mortefi
from src.char.Verina import Verina
from src.task.BaseCombatTask import BaseCombatTask, NotInCombatException

TEAM = (Mortefi, Chixia, Verina)
TEAM_KEY = "Chixia__Mortefi__Verina"


class FakeTask:
    has_char = BaseCombatTask.has_char

    def __init__(self):
        self.chars = []
        self.released = []
        self.errors = []

    def mouse_up(self, *args, **kwargs):
        self.released.append("mouse")

    def send_key_up(self, key, after_sleep=0):
        self.released.append(key)

    def get_resonance_key(self):
        return "e"

    def get_liberation_key(self):
        return "r"

    def get_echo_key(self):
        return "q"

    def log_error(self, message, exception=None, notify=False):
        self.errors.append((message, notify))


def mortefi_code(body="        pass", init=""):
    return (
        "from src.char.BaseChar import BaseChar\n\n\n"
        "class Mortefi(BaseChar):\n"
        "    custom_marker = True\n\n"
        "    def __init__(self, *args, **kwargs):\n"
        "        super().__init__(*args, **kwargs)\n"
        f"{init}"
        "        self.custom_only = 1\n\n"
        "    def do_perform(self):\n"
        f"{body}\n"
    )


VERINA_CODE = (
    "from src.char.BaseChar import BaseChar\n\n\n"
    "class Verina(BaseChar):\n"
    "    def do_perform(self):\n"
    "        pass\n"
)


class TestCustomTeamGuard(unittest.TestCase):
    def setUp(self):
        self.old_config_folder = Config.config_folder
        self.temp_dir = tempfile.TemporaryDirectory()
        Config.config_folder = self.temp_dir.name
        clear_custom_char_cache()
        clear_team_char_cache()
        create_custom_team(TEAM)

    def tearDown(self):
        clear_custom_char_cache()
        clear_team_char_cache()
        Config.config_folder = self.old_config_folder
        self.temp_dir.cleanup()

    @staticmethod
    def _party(task, third=None):
        task.chars = [
            Mortefi(task, 0, char_name=Labels.char_mortefi, confidence=0.99),
            Chixia(task, 1, char_name=Labels.char_chixia, confidence=0.99),
            third or Verina(task, 2, char_name=Labels.char_verina, confidence=0.99),
        ]
        return task.chars

    def test_custom_instance_reads_as_builtin(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code())
        save_team_char_code(TEAM, Verina, VERINA_CODE)
        task = FakeTask()
        apply_team_char_classes(task, self._party(task))

        mortefi, verina = task.chars[0], task.chars[2]
        self.assertTrue(is_guarded_team_char(mortefi))
        self.assertTrue(mortefi.custom_marker)
        self.assertIsInstance(mortefi, Mortefi)
        self.assertIsInstance(verina, (Chixia, Verina))
        self.assertIs(task.has_char(Mortefi), mortefi)
        self.assertIs(task.has_char(Verina), verina)
        self.assertEqual(type(mortefi).__name__, "Mortefi")
        self.assertEqual(mortefi.name, "Mortefi")
        # super() in custom code keeps reaching BaseChar, builtin-only helpers stay reachable
        self.assertNotIn(Mortefi, type(mortefi).__mro__)
        self.assertIs(type(verina).do_perform, type(verina).__mro__[2].do_perform)
        self.assertIs(type(verina).should_stop, Verina.should_stop)
        self.assertFalse(is_guarded_team_char(task.chars[1]))

    def test_instance_is_reused_and_reverted_when_party_changes(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code())
        task = FakeTask()
        apply_team_char_classes(task, self._party(task))
        guarded = task.chars[0]
        guarded.last_res = 77.0
        apply_team_char_classes(task, task.chars)
        self.assertIs(task.chars[0], guarded)

        task.chars = task.chars[:2]
        apply_team_char_classes(task, task.chars)
        self.assertIs(type(task.chars[0]), Mortefi)
        self.assertEqual(task.chars[0].last_res, 77.0)

        apply_team_char_classes(task, self._party(task))
        self.assertTrue(is_guarded_team_char(task.chars[0]))
        task.chars[2] = BaseChar(task, 2, char_name="unknown")
        apply_team_char_classes(task, task.chars)
        self.assertIs(type(task.chars[0]), Mortefi)
        self.assertIs(type(task.chars[2]), BaseChar)

    def test_custom_init_values_survive_swap_and_runtime_state_carries(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code(init="        self.intro_motion_freeze_duration = 0.5\n"))
        task = FakeTask()
        old = self._party(task)[0]
        old.is_current_char = True
        old.has_intro = True
        old.last_switch_time = 42.0
        apply_team_char_classes(task, task.chars)

        new = task.chars[0]
        self.assertIsNot(new, old)
        self.assertEqual(new.intro_motion_freeze_duration, 0.5)
        self.assertEqual(new.custom_only, 1)
        self.assertTrue(new.is_current_char)
        self.assertTrue(new.has_intro)
        self.assertEqual(new.last_switch_time, 42.0)
        self.assertEqual(new.confidence, 0.99)
        self.assertIs(new.task, task)

    def test_programming_error_falls_back_to_builtin(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code("        self.no_such_attribute.go()"))
        task = FakeTask()
        apply_team_char_classes(task, self._party(task))
        guarded = task.chars[0]
        guarded.is_current_char = True
        guarded.last_res = 5.0

        with self.assertLogs("ok", level="INFO") as logs:
            guarded.perform()

        output = "\n".join(logs.output)
        self.assertRegex(output, rf"team_code_error team={TEAM_KEY} char=Mortefi error=AttributeError\(")
        self.assertIn("Traceback", output)
        self.assertRegex(output, rf"team_perform team={TEAM_KEY} char=Mortefi dt=\d+\.\d\d intro=0 result=error")
        self.assertEqual(task.released, ["mouse", "e", "r", "q"])
        self.assertIs(type(task.chars[0]), Mortefi)
        self.assertTrue(task.chars[0].is_current_char)
        self.assertEqual(task.chars[0].last_res, 5.0)
        self.assertEqual(len(task.errors), 1)
        self.assertTrue(task.errors[0][1])
        self.assertTrue(is_team_char_class_broken(TEAM, Mortefi))

        apply_team_char_classes(task, task.chars)
        self.assertIs(type(task.chars[0]), Mortefi)

        save_team_char_code(TEAM, Mortefi, mortefi_code("        pass  # fixed"))
        self.assertFalse(is_team_char_class_broken(TEAM, Mortefi))
        apply_team_char_classes(task, task.chars)
        self.assertTrue(is_guarded_team_char(task.chars[0]))

    def test_framework_control_exception_propagates(self):
        code = "from src.task.BaseCombatTask import NotInCombatException\n" + mortefi_code(
            "        raise NotInCombatException('out of combat')")
        save_team_char_code(TEAM, Mortefi, code)
        task = FakeTask()
        apply_team_char_classes(task, self._party(task))
        guarded = task.chars[0]

        with self.assertRaises(NotInCombatException):
            guarded.perform()
        self.assertIs(task.chars[0], guarded)
        self.assertFalse(is_team_char_class_broken(TEAM, Mortefi))
        self.assertEqual(task.errors, [])
        self.assertEqual(task.released, [])

    def test_hot_reload_swaps_to_new_guarded_class(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code())
        task = FakeTask()
        apply_team_char_classes(task, self._party(task))
        first = task.chars[0]
        first.last_res = 9.0

        save_team_char_code(TEAM, Mortefi, mortefi_code("        return 'v2'"))
        apply_team_char_classes(task, task.chars)

        second = task.chars[0]
        self.assertIsNot(type(second), type(first))
        self.assertTrue(is_guarded_team_char(second))
        self.assertIsInstance(second, Mortefi)
        self.assertEqual(second.do_perform(), "v2")
        self.assertEqual(second.last_res, 9.0)

        get_team_char_file(TEAM, Mortefi).write_text(
            get_team_char_file(TEAM, Mortefi).read_text(encoding="utf-8") + "\n# edit\n", encoding="utf-8")
        apply_team_char_classes(task, task.chars)
        self.assertIsNot(type(task.chars[0]), type(second))

    def test_log_lines(self):
        save_team_char_code(TEAM, Mortefi, mortefi_code())
        task = FakeTask()
        with self.assertLogs("ok", level="INFO") as logs:
            apply_team_char_classes(task, self._party(task))
        self.assertTrue(any(re.search(
            rf"team_code team={TEAM_KEY} custom=Mortefi builtin=Chixia,Verina$", line) for line in logs.output))

        with self.assertNoLogs("ok", level="INFO"):
            apply_team_char_classes(task, task.chars)

        task.chars[0].has_intro = True
        with self.assertLogs("ok", level="INFO") as logs:
            task.chars[0].perform()
        self.assertRegex(logs.output[-1],
                         rf"team_perform team={TEAM_KEY} char=Mortefi dt=\d+\.\d\d intro=1 result=ok$")

        task.chars = task.chars[:2]
        with self.assertLogs("ok", level="INFO") as logs:
            apply_team_char_classes(task, task.chars)
        output = "\n".join(logs.output)
        self.assertIn("team_code team=- custom=- builtin=Mortefi,Chixia", output)
        self.assertRegex(output, r"WARNING:ok:CustomCharLoader:team_code_skipped reason=party_size_2 chars=Mortefi,Chixia")

        self._party(task, BaseChar(task, 2, char_name="unknown"))
        with self.assertLogs("ok", level="INFO") as logs:
            apply_team_char_classes(task, task.chars)
        self.assertIn("team_code_skipped reason=unknown_char chars=Mortefi,Chixia,unknown", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
