import ast
import copy
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

import ok
from ok.util.GlobalConfig import GlobalConfig, create_basic_options
from ok.util.config import Config
from src.char.CustomCharLoader import (
    clear_custom_char_cache,
    clear_team_char_cache,
    create_custom_team,
    load_custom_char_class,
    load_team_char_class,
    save_custom_char_code,
    save_team_char_code,
)
from src.char.Chixia import Chixia
from src.char.Mortefi import Mortefi
from src.char.Verina import Verina
from src.disguise import (
    APP_BRAND,
    APP_SLUG,
    APP_USER_MODEL_ID,
    DISGUISE_CONFIG_NAME,
    DISGUISE_DEFAULT_CONFIG,
    DOWNSTREAM_DOWNLOAD_URL,
    DOWNSTREAM_GITHUB_URL,
    NEUTRAL_WINDOW_TITLES,
    WINDOW_TITLE_MODES,
    apply_config_disguise,
    apply_runtime_disguise,
    apply_window_disguise,
    create_disguise_config_option,
    get_instance_lock_path,
    get_instance_mutex_name,
    get_overlay_class_name,
    get_session_random_title,
)
from src.globals import Globals

REPO_ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_ICON_PNG_SHA256 = "31a351737738"
UPSTREAM_ICON_ICO_SHA256 = "46cd28970089"


def _load_build_disguise_module():
    script_path = REPO_ROOT / ".github" / "scripts" / "apply_build_disguise.py"
    spec = importlib.util.spec_from_file_location("apply_build_disguise", script_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ensure_qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _DummyLabel:
    def __init__(self, text=""):
        self._text = text
        self.visible = bool(text)

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text


class _DummyTitleBar:
    def __init__(self, title="OK-WW", badge="v3.8.23 China Debug"):
        self.title_label = _DummyLabel(title)
        self.badge_label = _DummyLabel(badge)

    def set_title(self, title):
        self.title_label.setText(title)

    def set_badge(self, text):
        self.badge_label.setText(text or "")
        self.badge_label.visible = bool(text)


class _DummyTray:
    def __init__(self):
        self.tooltip = "OK-WW"

    def setToolTip(self, text):
        self.tooltip = text

    def toolTip(self):
        return self.tooltip


class _DummySection:
    def __init__(self, title):
        self.titleLabel = _DummyLabel(title)
        self.widget = None
        self.hidden = False

    def hide(self):
        self.hidden = True


class _DummyAboutTab:
    def __init__(self):
        self.sections = [
            _DummySection("App update"),
            _DummySection("Disclaimer"),
            _DummySection("Other Projects"),
        ]

    @staticmethod
    def tr(text):
        return text


class _DummyQtApp:
    def __init__(self):
        self.app_name = "OK-WW"
        self.display_name = "OK-WW"
        self.org_name = ""

    def setApplicationName(self, value):
        self.app_name = value

    def setApplicationDisplayName(self, value):
        self.display_name = value

    def setOrganizationName(self, value):
        self.org_name = value


class _DummyAppWrapper:
    def __init__(self, global_config):
        self.app = _DummyQtApp()
        self.global_config = global_config


class _DummyMainWindow:
    def __init__(self, global_config):
        self.global_config = global_config
        self.app = _DummyAppWrapper(global_config)
        self._window_title = "OK-WW dev Debug"
        self.title_bar = _DummyTitleBar()
        self.tray = _DummyTray()
        self.about_tab = _DummyAboutTab()
        self.notification_manager = type("NM", (), {"app_name": "OK-WW"})()

    def setWindowTitle(self, title):
        self._window_title = title

    def windowTitle(self):
        return self._window_title


class TestDisguise(unittest.TestCase):
    def setUp(self):
        self.old_config_folder = Config.config_folder
        self.temp_dir = tempfile.TemporaryDirectory()
        Config.config_folder = self.temp_dir.name
        clear_custom_char_cache()
        clear_team_char_cache()

    def tearDown(self):
        clear_custom_char_cache()
        clear_team_char_cache()
        Config.config_folder = self.old_config_folder
        self.temp_dir.cleanup()

    def test_config_py_preserves_version_line_and_applies_disguise(self):
        config_py = (REPO_ROOT / "config.py").read_text(encoding="utf-8")
        lines = config_py.splitlines()
        self.assertRegex(
            lines[10].strip(),
            r'^version = "(?:dev|v?\d+\.\d+\.\d+(?:\.\d+)?(?:[-._][A-Za-z0-9._-]+)?)"$',
        )
        try:
            git_head_cfg = subprocess.run(
                ["git", "show", "HEAD:config.py"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            if git_head_cfg.returncode == 0 and git_head_cfg.stdout:
                head_lines = git_head_cfg.stdout.splitlines()
                if len(head_lines) > 10:
                    self.assertEqual(head_lines[10].strip(), 'version = "dev"')
        except OSError:
            pass
        self.assertIn("from src.disguise import apply_config_disguise", config_py)
        self.assertIn("apply_config_disguise(config)", config_py)

        from config import config as live_config

        self.assertEqual(live_config["gui_title"], APP_BRAND)
        self.assertEqual(live_config["gui_icon"], "icons/icon.png")
        for removed_key in ("mirrorchyan_rid", "update_pyappify", "log_file", "error_log_file"):
            self.assertNotIn(removed_key, live_config)
        for locale_key in ("default", "zh_CN"):
            self.assertEqual(live_config["links"][locale_key]["github"], DOWNSTREAM_GITHUB_URL)
            self.assertEqual(live_config["links"][locale_key]["download"], DOWNSTREAM_DOWNLOAD_URL)
            self.assertNotIn("faq", live_config["links"][locale_key])
            self.assertIn("discord", live_config["links"][locale_key])
        self.assertEqual(live_config["child_session"]["nick"], "Remote Session")
        self.assertIn(["src.gui.CharacterCodeTab", "CharacterCodeTab"], live_config["custom_tabs"])

    def test_apply_config_disguise_idempotence_shortcuts_and_custom_tasks_opt_in(self):
        basic_opt = create_basic_options(enable_blur=True)
        sample = {
            "config_folder": self.temp_dir.name,
            "custom_tasks": True,
            "gui_title": "OK-WW",
            "mirrorchyan_rid": "okww",
            "update_pyappify": {"to_version": "1.2.3"},
            "log_file": "logs/ok-ww.log",
            "error_log_file": "logs/ok-ww_error.log",
            "child_session": {"resolution": (1920, 1080), "nick": "Wuthering Waves (Child Session)"},
            "links": {
                "default": {
                    "github": "https://github.com/ok-oldking/ok-wuthering-waves",
                    "discord": "https://discord.gg/vVyCatEBgA",
                    "faq": "https://ok-script.com/ok-ww/",
                },
                "zh_CN": {
                    "github": "https://github.com/ok-oldking/ok-wuthering-waves",
                    "faq": "https://ok-script.com/ok-ww",
                },
            },
            "global_configs": [basic_opt],
        }

        apply_config_disguise(sample)
        apply_config_disguise(sample)

        self.assertFalse(sample["custom_tasks"])
        self.assertFalse(basic_opt.default_config["Create Start Menu Shortcut"])
        self.assertFalse(basic_opt.default_config["Create Desktop Shortcut"])

        disguise_opts = [opt for opt in sample["global_configs"] if opt.name == DISGUISE_CONFIG_NAME]
        self.assertEqual(len(disguise_opts), 1)
        opt = disguise_opts[0]
        self.assertTrue(opt.show_at_tab)
        self.assertEqual(opt.default_config, DISGUISE_DEFAULT_CONFIG)
        self.assertEqual(opt.config_type["Window Title Mode"]["options"], WINDOW_TITLE_MODES)

        # Persisting Enable Custom Script Folder=True enables custom_tasks on config load
        disguise_json = Path(self.temp_dir.name) / f"{DISGUISE_CONFIG_NAME}.json"
        disguise_json.write_text(json.dumps({"Enable Custom Script Folder": True}), encoding="utf-8")
        sample_opted_in = copy.deepcopy({k: v for k, v in sample.items() if k != "global_configs"})
        sample_opted_in["global_configs"] = [create_basic_options(enable_blur=True)]
        apply_config_disguise(sample_opted_in)
        self.assertTrue(sample_opted_in["custom_tasks"])

    def test_all_entrypoints_call_apply_runtime_disguise_before_ok(self):
        for entrypoint in ("main.py", "main_debug.py", "main_web.py", "main_web_debug.py"):
            source = (REPO_ROOT / entrypoint).read_text(encoding="utf-8")
            tree = ast.parse(source, filename=entrypoint)
            calls = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                    if name in ("apply_runtime_disguise", "OK"):
                        calls.append((node.lineno, name))
            calls.sort()
            names = [name for _, name in calls]
            self.assertIn("apply_runtime_disguise", names, entrypoint)
            self.assertIn("OK", names, entrypoint)
            self.assertLess(
                names.index("apply_runtime_disguise"),
                names.index("OK"),
                f"{entrypoint} must call apply_runtime_disguise(config) before OK(config)",
            )

    def test_runtime_disguise_patches_overlay_mutex_logger_icons_and_services(self):
        test_cfg = {"config_folder": self.temp_dir.name}
        apply_runtime_disguise(test_cfg)
        apply_runtime_disguise(test_cfg)  # idempotent

        # 1. Win32 overlay class name
        from ok.ui.overlay import win32_gdi

        self.assertEqual(win32_gdi._window_class_name, get_overlay_class_name())
        self.assertRegex(win32_gdi._window_class_name, r"^LayeredCanvas\.[0-9A-F]{8}$")
        self.assertNotIn("ok-script", win32_gdi._window_class_name)

        # 2. Mutex & .instance.lock path (without touching repo configs/ or %TEMP%\ok-script-*.pid)
        from ok.util import process as process_mod

        self.assertIs(ok.check_mutex, process_mod.check_mutex)
        expected_mutex = get_instance_mutex_name()
        if os.name == "nt":
            self.assertRegex(expected_mutex, r"^Local\\lh_inst_[0-9a-f]{16}$")
        expected_lock = get_instance_lock_path(test_cfg)
        self.assertEqual(Path(expected_lock), Path(self.temp_dir.name) / ".instance.lock")

        old_handle = process_mod._mutex_handle
        old_owner = process_mod._mutex_owner_file
        try:
            process_mod._mutex_handle = None
            process_mod._mutex_owner_file = None
            with patch.object(process_mod, "_try_create_instance_lock", return_value=12345) as mock_lock:
                self.assertTrue(process_mod.check_mutex(gui=True))
                mock_lock.assert_called_once_with(expected_mutex)
            self.assertTrue(Path(expected_lock).is_file())
            owner_payload = json.loads(Path(expected_lock).read_text(encoding="ascii"))
            self.assertEqual(owner_payload["pid"], os.getpid())
            self.assertEqual(owner_payload["mode"], "gui")

            # Contended GUI startup triggers console-instance replacement using .instance.lock
            process_mod._mutex_handle = None
            with patch.object(process_mod, "_try_create_instance_lock", side_effect=[None, 67890]), \
                    patch.object(process_mod, "_terminate_previous_instances", return_value=True) as mock_term:
                self.assertTrue(process_mod.check_mutex(wait_time=1, kill_wait_time=1, gui=True))
                mock_term.assert_called_once_with(expected_lock, replace_console=True)
        finally:
            if Path(expected_lock).exists():
                Path(expected_lock).unlink(missing_ok=True)
            process_mod._mutex_handle = old_handle
            process_mod._mutex_owner_file = old_owner

        # 3. Logger default name=APP_SLUG & LogPage default log_file
        from ok.util import logger as logger_mod

        self.assertIs(ok.config_logger, logger_mod.config_logger)
        with patch.dict(os.environ, {"OK_DISABLE_FILE_LOG": "1"}):
            logger_mod.config_logger({"debug": False})

        _ensure_qapp()
        from ok.ui.qt.shell.log_page import LogPage

        with patch.object(tempfile, "gettempdir", return_value=self.temp_dir.name):
            log_page = LogPage()
        try:
            self.assertEqual(log_page.log_file, Path.cwd() / "logs" / f"{APP_SLUG}.log")
            if not log_page.log_file.exists():
                log_page.poll()
                self.assertNotIn("ok-script.log", log_page.status_label.text())
        finally:
            log_page.timer.stop()
            log_page.deleteLater()

        # 4. Qt kit icons & qss cache directory redirected to <temp>/lunar-helper-ui-icons
        from ok.ui.qt.kit import icons as icons_mod
        from ok.ui.qt.kit import qss as qss_mod

        self.assertIs(qss_mod.icon_file, icons_mod.icon_file)
        with patch.object(tempfile, "gettempdir", return_value=self.temp_dir.name):
            svg_path = Path(icons_mod.icon_file("check", "#FFFFFF"))
            self.assertEqual(svg_path.parent.name, f"{APP_SLUG}-ui-icons")
            self.assertTrue(svg_path.is_file())
            self.assertFalse((Path(self.temp_dir.name) / "ok-kit-icons").exists())

        # 5. WindowsSystemNotifier, WindowsScheduleManager, and child_session prefixes
        from ok.notification import system as system_mod

        with patch.object(system_mod.threading, "Thread") as mock_thread:
            mock_thread.return_value = MagicMock()
            with patch.object(system_mod.threading.Event, "wait", return_value=True):
                notifier = system_mod.WindowsSystemNotifier()
                self.assertEqual(notifier.app_name, APP_BRAND)
                self.assertTrue(notifier.app_id.startswith(APP_USER_MODEL_ID))
                self.assertNotIn("ok-script", notifier.app_id)

        from ok.util.windows_schedule import TriggerType, WindowsScheduleManager

        ws_mgr = WindowsScheduleManager(config={"gui_title": APP_BRAND})
        self.assertEqual(ws_mgr.ORIGINAL_NAME_TAG, f"[{APP_SLUG}-original-name]")
        self.assertEqual(ws_mgr.SCHEDULE_ROOT_PATH, f"\\{APP_BRAND}")
        xml = ws_mgr._generate_task_xml("Daily", 1, TriggerType.DAILY)
        self.assertIn(f"<Author>{APP_BRAND}</Author>", xml)
        self.assertNotIn("ok-script", xml)

        from ok.child_session import agent_server, credentials, host, launcher, protocol

        with patch.dict(os.environ, {"LOCALAPPDATA": self.temp_dir.name}):
            state_dir = Path(protocol.state_dir())
            self.assertEqual(state_dir.parts[-2:], (APP_SLUG, "child_session"))
        self.assertEqual(credentials.CRED_TARGET, f"{APP_SLUG}/child-session/localhost")
        self.assertEqual(credentials.CONNECT_TARGETS[0], f"{APP_SLUG}/child-session/localhost")
        self.assertTrue(host.autostart_name(self.temp_dir.name).startswith(f"{APP_SLUG}-child-session-"))

        with patch("ctypes.windll.kernel32.CreateMutexW", return_value=999) as mock_cm, \
                patch("ctypes.windll.kernel32.GetLastError", return_value=0):
            agent_server._single_instance(self.temp_dir.name)
            mutex_arg = mock_cm.call_args[0][2]
            self.assertTrue(mutex_arg.startswith(f"Local\\{APP_SLUG}-child-session-agent-"))

        with patch.object(launcher, "_run_schtasks", return_value=(0, "OK")) as mock_schtasks, \
                patch.object(launcher.time, "sleep"):
            ok_flag, _ = launcher.launch_via_system_task(2, self.temp_dir.name)
            self.assertTrue(ok_flag)
            create_args = mock_schtasks.call_args_list[0][0][0]
            tn_index = create_args.index("/TN") + 1
            self.assertTrue(create_args[tn_index].startswith("LunarHelper_ChildAgent_"))
            self.assertNotIn("OkScript", create_args[tn_index])

    def test_window_disguise_modes_globals_live_refresh_and_qt_config_tab(self):
        global_cfg = GlobalConfig([create_disguise_config_option()])
        disguise_cfg = global_cfg.get_config(DISGUISE_CONFIG_NAME)
        window = _DummyMainWindow(global_cfg)

        get_session_random_title(reset=True)
        glbs = Globals(exit_event=None)

        with patch("ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID") as mock_aumid:
            glbs.on_show_main_window(window)
            if sys.platform == "win32":
                mock_aumid.assert_called_with("LunarHelper.DesktopApp")

        # 1. Default Random mode: session-stable "<Neutral Label> - <4HEX>" and hidden badge
        random_title = window.windowTitle()
        pattern = rf"^({'|'.join(re.escape(t) for t in NEUTRAL_WINDOW_TITLES)}) - [0-9A-F]{{4}}$"
        self.assertRegex(random_title, pattern)
        self.assertEqual(window.title_bar.title_label.text(), random_title)
        self.assertEqual(window.title_bar.badge_label.text(), "")
        self.assertFalse(window.title_bar.badge_label.visible)
        self.assertEqual(window.tray.toolTip(), random_title)
        self.assertEqual(window.app.app.app_name, random_title)
        self.assertEqual(window.app.app.display_name, random_title)
        self.assertEqual(window.app.app.org_name, APP_BRAND)
        self.assertTrue(window.about_tab.sections[2].hidden)
        self.assertFalse(window.about_tab.sections[0].hidden)

        # Calling apply_window_disguise again keeps the same session-stable random title
        self.assertEqual(apply_window_disguise(window), random_title)

        # 2. Live refresh on Disguise Config edit -> Static mode
        disguise_cfg["Window Title Mode"] = "Static"
        self.assertEqual(window.windowTitle(), APP_BRAND)
        self.assertEqual(window.tray.toolTip(), APP_BRAND)

        # 3. Live refresh -> Custom mode + fallback when blank
        disguise_cfg["Custom Window Title"] = "Quarterly Budget"
        disguise_cfg["Window Title Mode"] = "Custom"
        self.assertEqual(window.windowTitle(), "Quarterly Budget")
        disguise_cfg["Custom Window Title"] = "   "
        self.assertEqual(window.windowTitle(), APP_BRAND)

        # 4. Live refresh -> toggling Hide Version Badge in Window Title restores/clears badge
        disguise_cfg["Hide Version Badge in Window Title"] = False
        self.assertEqual(window.title_bar.badge_label.text(), "v3.8.23 China Debug")
        disguise_cfg["Hide Version Badge in Window Title"] = True
        self.assertEqual(window.title_bar.badge_label.text(), "")

        # 5. Offscreen Qt GlobalConfigTab renders Disguise Config editors cleanly
        _ensure_qapp()
        from ok.ui.qt.settings.GlobalConfigTab import GlobalConfigTab

        with patch.object(tempfile, "gettempdir", return_value=self.temp_dir.name):
            tab = GlobalConfigTab(disguise_cfg, create_disguise_config_option())
        try:
            for expected_key in DISGUISE_DEFAULT_CONFIG:
                self.assertIn(expected_key, tab.config_widget_by_key)
        finally:
            tab.deleteLater()

    def test_custom_char_loader_uses_disguised_module_prefixes(self):
        char_code = (
            "from src.char.Mortefi import Mortefi as BuiltinMortefi\n\n"
            "class Mortefi(BuiltinMortefi):\n"
            "    disguise_test_flag = True\n"
        )
        save_custom_char_code(Mortefi, char_code, use_custom=True)
        custom_cls = load_custom_char_class(Mortefi)
        self.assertTrue(custom_cls.__module__.startswith("lh_custom_char_"))
        self.assertNotIn("ok_ww", custom_cls.__module__)

        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        save_team_char_code(team, Mortefi, char_code)
        team_cls = load_team_char_class(Mortefi, team)
        self.assertTrue(team_cls.__module__.startswith("lh_team_"))
        self.assertNotIn("ok_ww", team_cls.__module__)

        from src.gui.CharacterCodeTab import WORKSHOP_USER_AGENT

        self.assertEqual(WORKSHOP_USER_AGENT, "ok-wuthering-waves")

    def test_icons_and_package_metadata_are_disguised(self):
        png_path = REPO_ROOT / "icons" / "icon.png"
        ico_path = REPO_ROOT / "icons" / "icon.ico"
        self.assertTrue(png_path.is_file())
        self.assertTrue(ico_path.is_file())

        png_sha = hashlib.sha256(png_path.read_bytes()).hexdigest()
        ico_sha = hashlib.sha256(ico_path.read_bytes()).hexdigest()
        self.assertFalse(png_sha.startswith(UPSTREAM_ICON_PNG_SHA256))
        self.assertFalse(ico_sha.startswith(UPSTREAM_ICON_ICO_SHA256))

        with Image.open(png_path) as png_img:
            self.assertEqual(png_img.size, (256, 256))
            self.assertEqual(png_img.mode, "RGBA")

        ico_bytes = ico_path.read_bytes()
        reserved, ico_type, count = struct.unpack_from("<HHH", ico_bytes, 0)
        self.assertEqual((reserved, ico_type, count), (0, 1, 6))
        sizes = []
        for idx in range(count):
            width, height = struct.unpack_from("<BB", ico_bytes, 6 + idx * 16)
            sizes.append((width or 256, height or 256))
        self.assertEqual(sorted(sizes), [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(pyproject["project"]["name"], APP_SLUG)
        self.assertEqual(pyproject["project"]["urls"]["Repository"], DOWNSTREAM_GITHUB_URL)

        setup_text = (REPO_ROOT / "setup.py").read_text(encoding="utf-8")
        ast.parse(setup_text, filename="setup.py")
        self.assertIn(f'name="{APP_SLUG}"', setup_text)
        self.assertIn(DOWNSTREAM_GITHUB_URL, setup_text)
        self.assertNotIn("ok-ww", setup_text)
        self.assertNotIn("ok-oldking", setup_text)

    def test_apply_build_disguise_cli_scrubs_and_verifies_temp_ok_copy(self):
        build_disguise = _load_build_disguise_module()
        purelib_ok = Path(sysconfig.get_paths()["purelib"]) / "ok"
        installed_ok_root = purelib_ok if purelib_ok.is_dir() else Path(ok.__file__).resolve().parent
        temp_ok = Path(self.temp_dir.name) / "ok"

        sample_rel_files = (
            "__init__.py",
            "ui/overlay/win32_gdi.py",
            "util/process.py",
            "util/logger.py",
            "ui/qt/resources.py",
            "ui/qt/shell/log_page.py",
            "ui/qt/kit/icons.py",
            "notification/system.py",
            "notification/manager.py",
            "notification/providers.py",
            "util/windows_schedule.py",
            "ui/qt/tasks/schedule_index_sync.py",
            "child_session/protocol.py",
            "child_session/agent.py",
            "child_session/agent_server.py",
            "child_session/credentials.py",
            "child_session/host.py",
            "child_session/launcher.py",
            "ui/qt/about/MirrorChyan.py",
            "ui/qt/shell/diagnostics.py",
            "update/inline_ok_requirements.py",
        )
        for rel in sample_rel_files:
            src = installed_ok_root / rel
            if not src.is_file():
                src = Path(ok.__file__).resolve().parent / rel
            if src.is_file():
                dst = temp_ok / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        resources_dst = temp_ok / "ui/qt/resources.py"
        self.assertTrue(resources_dst.is_file())
        orig_resources_bytes = resources_dst.read_bytes()

        # If running against an environment where site-packages/ok was pre-scrubbed,
        # seed a synthetic unscrubbed module so --verify failure detection is still tested.
        if not build_disguise.verify_ok_tree(temp_ok):
            (temp_ok / "_unscrubbed_fixture.py").write_text(
                'OVERLAY_CLASS = "ok-script.Win32GdiOverlay"\n'
                'def config_logger(config=None, name="ok-script"):\n'
                '    return name\n',
                encoding="utf-8",
            )

        # Unscrubbed copy must fail --verify
        self.assertEqual(build_disguise.main(["--ok-dir", str(temp_ok), "--verify"]), 1)

        # Scrubbing succeeds and AST-validates all touched files
        exit_code = build_disguise.main(
            ["--ok-dir", str(temp_ok), "--slug", APP_SLUG, "--brand", APP_BRAND]
        )
        self.assertEqual(exit_code, 0)

        # Post-scrub --verify succeeds
        self.assertEqual(build_disguise.main(["--ok-dir", str(temp_ok), "--verify"]), 0)

        # Compiled Qt RCC resources.py must remain 100% byte-identical and loadable by QTranslator
        self.assertEqual(resources_dst.read_bytes(), orig_resources_bytes)
        _ensure_qapp()
        from PySide6.QtCore import QTranslator
        import ok.ui.qt.resources as live_rcc

        rcc_spec = importlib.util.spec_from_file_location("_test_scrubbed_rcc", resources_dst)
        scrubbed_rcc = importlib.util.module_from_spec(rcc_spec)
        live_rcc.qCleanupResources()
        try:
            rcc_spec.loader.exec_module(scrubbed_rcc)
            self.assertTrue(QTranslator().load(":/i18n/ja_JP.qm"))
        finally:
            if hasattr(scrubbed_rcc, "qCleanupResources"):
                scrubbed_rcc.qCleanupResources()
            live_rcc.qInitResources()

        # Spot-check key scrubbed contents
        self.assertIn(
            "LayeredCanvas.",
            (temp_ok / "ui/overlay/win32_gdi.py").read_text(encoding="utf-8"),
        )
        self.assertIn(
            f"name='{APP_SLUG}'",
            (temp_ok / "util/logger.py").read_text(encoding="utf-8"),
        )
        self.assertIn(
            f'"{APP_SLUG}-ui-icons"',
            (temp_ok / "ui/qt/kit/icons.py").read_text(encoding="utf-8"),
        )
        self.assertIn(
            f"<Author>{APP_BRAND}</Author>",
            (temp_ok / "util/windows_schedule.py").read_text(encoding="utf-8"),
        )

        # Second scrub pass is completely idempotent (0 files touched)
        touched_again = build_disguise.scrub_ok_tree(temp_ok, slug=APP_SLUG, brand=APP_BRAND)
        self.assertEqual(touched_again, [])


if __name__ == "__main__":
    unittest.main()
