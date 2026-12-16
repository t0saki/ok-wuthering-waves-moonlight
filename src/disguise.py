"""Central configuration, runtime, and window disguise layer for Lunar Helper."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import time
import uuid
import weakref
from pathlib import Path

from ok import ConfigOption, Icon
from ok.util.config import Config
from ok.util.file import get_relative_path

APP_SLUG = os.environ.get("LUNAR_APP_SLUG", "lunar-helper")
APP_BRAND = os.environ.get("LUNAR_APP_BRAND", "Lunar Helper")


def _brand_token(brand: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", brand or "")
    return "".join(token[:1].upper() + token[1:] for token in tokens) or "LunarHelper"


APP_USER_MODEL_ID = (
    "LunarHelper.DesktopApp"
    if APP_BRAND == "Lunar Helper"
    else f"{_brand_token(APP_BRAND)}.DesktopApp"
)

DOWNSTREAM_GITHUB_URL = "https://github.com/t0saki/ok-wuthering-waves-moonlight"
DOWNSTREAM_DOWNLOAD_URL = "https://github.com/t0saki/ok-wuthering-waves-moonlight/releases/latest"

DISGUISE_CONFIG_NAME = "Disguise Config"
WINDOW_TITLE_MODES = ["Random", "Static", "Custom"]

NEUTRAL_WINDOW_TITLES = (
    "Workspace Notes",
    "Reference Viewer",
    "Document Reader",
    "Layout Preview",
    "Task Planner",
    "Clipboard Studio",
    "Media Organizer",
    "Notebook Sync",
)

DISGUISE_DEFAULT_CONFIG = {
    "Window Title Mode": "Random",
    "Custom Window Title": "Workspace Notes",
    "Hide Version Badge in Window Title": True,
    "Enable Custom Script Folder": False,
}

DISGUISE_CONFIG_DESCRIPTION = {
    "Window Title Mode": "Choose Random (neutral session title), Static (Lunar Helper), or Custom.",
    "Custom Window Title": "Window caption used when Window Title Mode is set to Custom.",
    "Hide Version Badge in Window Title": "Hide the version/profile badge in the window title bar.",
    "Enable Custom Script Folder": "Enable loading custom task scripts from ok_tasks on next startup.",
}

DISGUISE_CONFIG_TYPE = {
    "Window Title Mode": {
        "type": "drop_down",
        "options": list(WINDOW_TITLE_MODES),
    },
    "Custom Window Title": {
        "type": "line_edit",
    },
}


def _validate_disguise_config(key: str, value):
    if key == "Window Title Mode" and value not in WINDOW_TITLE_MODES:
        return False, f"Window Title Mode must be one of {WINDOW_TITLE_MODES}"
    return True, ""


def create_disguise_config_option() -> ConfigOption:
    return ConfigOption(
        DISGUISE_CONFIG_NAME,
        dict(DISGUISE_DEFAULT_CONFIG),
        description="Window title and runtime disguise settings",
        config_description=dict(DISGUISE_CONFIG_DESCRIPTION),
        config_type={k: dict(v) for k, v in DISGUISE_CONFIG_TYPE.items()},
        validator=_validate_disguise_config,
        icon=Icon.APPLICATION,
        show_at_tab=True,
    )


disguise_config_option = create_disguise_config_option()

_session_random_title: str | None = None
_active_config_ref: dict | None = None
_runtime_disguise_applied = False


def get_session_random_title(reset: bool = False) -> str:
    """Return a session-stable neutral productivity window title with a 4-hex suffix."""
    global _session_random_title
    if reset or not _session_random_title:
        label = secrets.choice(NEUTRAL_WINDOW_TITLES)
        suffix = secrets.token_hex(2).upper()
        _session_random_title = f"{label} - {suffix}"
    return _session_random_title


def _resolve_config_folder(config: dict | None = None) -> str:
    if Config.config_folder and Config.config_folder != "configs":
        return str(Config.config_folder)
    if isinstance(config, dict) and config.get("config_folder"):
        return str(config["config_folder"])
    if isinstance(_active_config_ref, dict) and _active_config_ref.get("config_folder"):
        return str(_active_config_ref["config_folder"])
    return str(Config.config_folder or "configs")


def _read_persisted_disguise_json(config: dict | None = None) -> dict:
    """Read persisted Disguise Config.json without creating files or folders."""
    folder = _resolve_config_folder(config)
    path = Path(get_relative_path(folder, f"{DISGUISE_CONFIG_NAME}.json"))
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}


def _patch_shortcut_defaults() -> None:
    try:
        from ok.util import GlobalConfig as global_config_mod

        for key in (
            global_config_mod.CREATE_START_MENU_SHORTCUT,
            global_config_mod.CREATE_DESKTOP_SHORTCUT,
        ):
            if key in global_config_mod._basic_options_default:
                global_config_mod._basic_options_default[key] = False
            if key in global_config_mod._shortcut_options_default:
                global_config_mod._shortcut_options_default[key] = False
    except Exception:
        pass


def apply_config_disguise(config: dict) -> dict:
    """Sanitize upstream identifiers in app config and register Disguise Config."""
    if not isinstance(config, dict):
        return config

    config["gui_title"] = APP_BRAND
    config["gui_icon"] = "icons/icon.png"

    for dead_or_upstream_key in ("mirrorchyan_rid", "update_pyappify", "log_file", "error_log_file"):
        config.pop(dead_or_upstream_key, None)

    links = config.get("links")
    if not isinstance(links, dict):
        links = {}
        config["links"] = links
    for locale_key in set(links.keys()) | {"default", "zh_CN"}:
        locale_links = links.get(locale_key)
        if not isinstance(locale_links, dict):
            locale_links = {}
            links[locale_key] = locale_links
        locale_links["github"] = DOWNSTREAM_GITHUB_URL
        locale_links["download"] = DOWNSTREAM_DOWNLOAD_URL
        faq_url = str(locale_links.get("faq") or "")
        if "ok-script.com" in faq_url or "ok-oldking" in faq_url or "ok-ww" in faq_url:
            locale_links.pop("faq", None)

    child_session = config.get("child_session")
    if isinstance(child_session, dict):
        child_session["nick"] = "Remote Session"

    persisted = _read_persisted_disguise_json(config)
    config["custom_tasks"] = bool(persisted.get("Enable Custom Script Folder") is True)

    _patch_shortcut_defaults()

    global_configs = config.get("global_configs")
    if not isinstance(global_configs, list):
        global_configs = []
        config["global_configs"] = global_configs

    existing_disguise_idx = None
    for idx, option in enumerate(global_configs):
        opt_name = getattr(option, "name", None)
        if isinstance(getattr(option, "config_description", None), dict):
            for desc_key, desc_val in list(option.config_description.items()):
                if isinstance(desc_val, str) and "OK-WW" in desc_val:
                    option.config_description[desc_key] = desc_val.replace("OK-WW", APP_BRAND)
        if opt_name == "Basic Options" and isinstance(getattr(option, "default_config", None), dict):
            for shortcut_key in ("Create Start Menu Shortcut", "Create Desktop Shortcut"):
                if shortcut_key in option.default_config:
                    option.default_config[shortcut_key] = False
        elif opt_name == DISGUISE_CONFIG_NAME:
            existing_disguise_idx = idx

    option_to_use = create_disguise_config_option()
    if existing_disguise_idx is None:
        global_configs.append(option_to_use)
    else:
        global_configs[existing_disguise_idx] = option_to_use

    return config


def get_overlay_class_name(cwd: str | None = None) -> str:
    norm_cwd = os.path.normcase(os.path.realpath(os.path.abspath(cwd or os.getcwd())))
    digest = hashlib.md5(f"{APP_SLUG}:overlay:{norm_cwd}".encode("utf-8")).hexdigest()[:8].upper()
    return f"LayeredCanvas.{digest}"


def get_instance_mutex_name(cwd: str | None = None) -> str:
    norm_cwd = os.path.normcase(os.path.realpath(os.path.abspath(cwd or os.getcwd())))
    salted_md5_16 = hashlib.md5(f"{APP_SLUG}:instance:{norm_cwd}".encode("utf-8")).hexdigest()[:16]
    if os.name == "nt":
        return f"Local\\lh_inst_{salted_md5_16}"
    return f"lh_inst_{salted_md5_16}"


def get_instance_lock_path(config: dict | None = None) -> str:
    folder = _resolve_config_folder(config)
    return get_relative_path(folder, ".instance.lock")


def _patch_overlay() -> None:
    try:
        from ok.ui.overlay import win32_gdi

        win32_gdi._window_class_name = get_overlay_class_name()
    except Exception:
        pass


def _patch_process_mutex() -> None:
    import ok
    from ok.util import process as process_mod

    if getattr(process_mod.check_mutex, "_lunar_disguise_patched", False):
        if "check_mutex" in ok.__dict__:
            ok.__dict__["check_mutex"] = process_mod.check_mutex
        return

    orig_try_create_lock = process_mod._try_create_instance_lock

    def _disguised_try_create_instance_lock(name):
        if process_mod.IS_WINDOWS:
            return orig_try_create_lock(name)
        import fcntl

        safe_name = str(name).replace("\\", "_").replace("/", "_")
        lock_path = os.path.join(tempfile.gettempdir(), f"{APP_SLUG}-{safe_name}.lock")
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return None
        return fd

    def _disguised_check_mutex(wait_time=5, kill_wait_time=3, gui=False):
        if process_mod._mutex_handle:
            return True
        mutex_name = get_instance_mutex_name()
        owner_file = get_instance_lock_path(_active_config_ref)
        owner_dir = os.path.dirname(owner_file)
        if owner_dir:
            os.makedirs(owner_dir, exist_ok=True)
        mutex = process_mod._try_create_instance_lock(mutex_name)
        process_mod.logger.info(f"_CreateMutex {mutex_name}")
        if mutex is None:
            process_mod.logger.error(
                f"Another instance of this application is already running {mutex_name}. "
                "Waiting for it to disappear."
            )

            def try_acquire():
                temp_mutex = process_mod._try_create_instance_lock(mutex_name)
                if temp_mutex is not None:
                    if owner_dir:
                        os.makedirs(owner_dir, exist_ok=True)
                    process_mod._retain_mutex(temp_mutex, owner_file, gui=gui)
                    process_mod.logger.info(f"Mutex {mutex_name} disappeared. Proceeding.")
                    return True
                return False

            if gui:
                process_mod._terminate_previous_instances(owner_file, replace_console=True)

            deadline = time.monotonic() + max(0, wait_time)
            while time.monotonic() < deadline:
                if try_acquire():
                    return True
                time.sleep(0.25)

            process_mod.logger.warning(
                f"Mutex {mutex_name} still exists after {wait_time} seconds; checking its recorded owner."
            )
            if not process_mod._terminate_previous_instances(owner_file):
                process_mod.logger.error("No safely identifiable previous instance could be terminated.")
                return False

            deadline = time.monotonic() + max(0, kill_wait_time)
            while time.monotonic() < deadline:
                if try_acquire():
                    return True
                time.sleep(0.25)
            process_mod.logger.error(
                f"Mutex {mutex_name} was not released after terminating its recorded owner."
            )
            return False

        process_mod._retain_mutex(mutex, owner_file, gui=gui)
        return True

    _disguised_try_create_instance_lock._lunar_disguise_patched = True
    _disguised_check_mutex._lunar_disguise_patched = True
    process_mod._try_create_instance_lock = _disguised_try_create_instance_lock
    process_mod.check_mutex = _disguised_check_mutex
    if "check_mutex" in ok.__dict__:
        ok.__dict__["check_mutex"] = _disguised_check_mutex


def _patch_logger_and_log_page() -> None:
    import ok
    from ok.util import logger as logger_mod

    if not getattr(logger_mod.config_logger, "_lunar_disguise_patched", False):
        orig_config_logger = logger_mod.config_logger

        def _disguised_config_logger(config=None, name=None):
            effective_name = APP_SLUG if (not name or name == "ok-script") else name
            return orig_config_logger(config=config, name=effective_name)

        _disguised_config_logger._lunar_disguise_patched = True
        logger_mod.config_logger = _disguised_config_logger

    if "config_logger" in ok.__dict__:
        ok.__dict__["config_logger"] = logger_mod.config_logger

    try:
        from ok.ui.qt.shell import log_page as log_page_mod

        log_page_cls = log_page_mod.LogPage
        if not getattr(log_page_cls.__init__, "_lunar_disguise_patched", False):
            orig_log_page_init = log_page_cls.__init__
            orig_log_page_poll = log_page_cls.poll

            def _disguised_log_page_init(self, log_file=None, parent=None):
                if log_file is None:
                    log_file = Path.cwd() / "logs" / f"{APP_SLUG}.log"
                orig_log_page_init(self, log_file=log_file, parent=parent)

            def _disguised_log_page_poll(self):
                orig_log_page_poll(self)
                if not self.log_file.exists() and hasattr(self, "status_label"):
                    txt = self.status_label.text()
                    if "ok-script.log" in txt:
                        self.status_label.setText(txt.replace("ok-script.log", self.log_file.name))

            _disguised_log_page_init._lunar_disguise_patched = True
            log_page_cls.__init__ = _disguised_log_page_init
            log_page_cls.poll = _disguised_log_page_poll
    except ImportError:
        pass


def _patch_kit_icons_and_about() -> None:
    try:
        from ok.ui.qt.kit import icons as icons_mod
        from ok.ui.qt.kit import qss as qss_mod

        if not getattr(icons_mod.icon_file, "_lunar_disguise_patched", False):
            def _disguised_icon_file(name: str, color, stroke_width: float = 1.75) -> str:
                markup = icons_mod.svg_markup(name, color, stroke_width)
                digest = hashlib.sha1(markup.encode("utf-8")).hexdigest()[:12]
                folder = Path(tempfile.gettempdir()) / f"{APP_SLUG}-ui-icons"
                path = folder / f"{name}-{digest}.svg"
                if not path.exists():
                    folder.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_suffix(f".{os.getpid()}.tmp")
                    tmp.write_text(markup, encoding="utf-8")
                    os.replace(tmp, path)
                return path.as_posix()

            _disguised_icon_file._lunar_disguise_patched = True
            icons_mod.icon_file = _disguised_icon_file

        qss_mod.icon_file = icons_mod.icon_file
    except ImportError:
        pass

    try:
        from ok.ui.qt.about import AboutTab as about_mod

        about_mod.AboutTab._other_projects = staticmethod(lambda _config=None: [])
    except ImportError:
        pass


def _patch_notifications() -> None:
    try:
        from ok.notification import system as system_mod

        notifier_cls = system_mod.WindowsSystemNotifier
        if not getattr(notifier_cls.__init__, "_lunar_disguise_patched", False):
            def _disguised_notifier_init(self, app_name=None, app_icon=None):
                effective_name = APP_BRAND if (not app_name or app_name == "ok-script") else str(app_name)
                self.app_name = effective_name
                self.app_icon = self._resolve_icon(app_icon)
                sanitized = re.sub(r"[^A-Za-z0-9._-]+", ".", self.app_name).strip(".")
                self.app_id = f"{APP_USER_MODEL_ID}.{sanitized}" if sanitized else APP_USER_MODEL_ID
                self._ready = system_mod.threading.Event()
                self._closed = False
                self._hwnd = 0
                self._hicon = 0
                self._registered = False
                self._thread = None
                if os.name == "nt":
                    self._thread = system_mod.threading.Thread(
                        target=self._run, name="WindowsSystemNotifier", daemon=True
                    )
                    self._thread.start()
                    self._ready.wait(2)

            def _disguised_notifier_run(self):
                try:
                    import win32api
                    import win32con
                    import win32gui

                    instance = win32api.GetModuleHandle(None)
                    try:
                        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(self.app_id)
                    except (AttributeError, OSError):
                        pass
                    class_name = f"{APP_SLUG}.SystemNotifier.{id(self)}"

                    def on_destroy(_hwnd, _message, _wparam, _lparam):
                        win32gui.PostQuitMessage(0)
                        return 0

                    window_class = win32gui.WNDCLASS()
                    window_class.hInstance = instance
                    window_class.lpszClassName = class_name
                    window_class.hIcon = self._load_icon(win32gui, win32con)
                    window_class.lpfnWndProc = {win32con.WM_DESTROY: on_destroy}
                    win32gui.RegisterClass(window_class)
                    self._hwnd = win32gui.CreateWindow(
                        class_name,
                        self.app_name,
                        win32con.WS_OVERLAPPED | win32con.WS_SYSMENU,
                        0,
                        0,
                        0,
                        0,
                        0,
                        0,
                        instance,
                        None,
                    )
                    self._hicon = window_class.hIcon
                    self._registered = system_mod._add_tray_icon(
                        self._hwnd, self._hicon, self.app_name, win32con.WM_USER + 20
                    )
                    if not self._registered:
                        raise RuntimeError("Shell_NotifyIconW(NIM_ADD) rejected the headless tray icon")
                except Exception as exception:
                    system_mod.logger.warning(f"Windows system notifier startup failed: {exception}")
                finally:
                    self._ready.set()
                if self._hwnd:
                    import win32gui

                    win32gui.PumpMessages()

            _disguised_notifier_init._lunar_disguise_patched = True
            notifier_cls.__init__ = _disguised_notifier_init
            notifier_cls._run = _disguised_notifier_run
    except ImportError:
        pass


def _patch_windows_schedule() -> None:
    try:
        from ok.util import windows_schedule as ws_mod

        mgr_cls = ws_mod.WindowsScheduleManager
        mgr_cls.ORIGINAL_NAME_TAG = f"[{APP_SLUG}-original-name]"
        if not getattr(mgr_cls.__init__, "_lunar_disguise_patched", False):
            orig_init = mgr_cls.__init__
            orig_gen_xml = mgr_cls._generate_task_xml

            def _disguised_ws_init(self, config=None):
                if config is None:
                    config = {"gui_title": APP_BRAND}
                orig_init(self, config=config)
                if getattr(self, "SCHEDULE_ROOT_PATH", "") == "\\ok-script":
                    self.SCHEDULE_ROOT_PATH = f"\\{APP_BRAND}"

            def _disguised_gen_xml(self, *args, **kwargs):
                xml = orig_gen_xml(self, *args, **kwargs)
                return xml.replace("<Author>ok-script</Author>", f"<Author>{APP_BRAND}</Author>")

            _disguised_ws_init._lunar_disguise_patched = True
            mgr_cls.__init__ = _disguised_ws_init
            mgr_cls._generate_task_xml = _disguised_gen_xml
    except ImportError:
        pass

    try:
        from ok.ui.qt.tasks import schedule_index_sync as sync_mod

        if not getattr(sync_mod._schedule_root_path, "_lunar_disguise_patched", False):
            orig_root_path = sync_mod._schedule_root_path

            def _disguised_schedule_root_path() -> str:
                root = orig_root_path()
                return f"\\{APP_BRAND}" if root == "\\ok-script" else root

            _disguised_schedule_root_path._lunar_disguise_patched = True
            sync_mod._schedule_root_path = _disguised_schedule_root_path
    except ImportError:
        pass


def _patch_child_session() -> None:
    try:
        from ok.child_session import protocol as protocol_mod

        if not getattr(protocol_mod.state_dir, "_lunar_disguise_patched", False):
            def _disguised_state_dir() -> str:
                base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
                path = os.path.join(base, APP_SLUG, "child_session")
                os.makedirs(path, exist_ok=True)
                return path

            _disguised_state_dir._lunar_disguise_patched = True
            protocol_mod.state_dir = _disguised_state_dir
    except ImportError:
        pass

    try:
        from ok.child_session import agent as agent_mod

        if not getattr(agent_mod._boot_log, "_lunar_disguise_patched", False):
            def _disguised_boot_log(message: str) -> None:
                try:
                    folder = os.path.join(
                        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                        APP_SLUG,
                        "child_session",
                    )
                    os.makedirs(folder, exist_ok=True)
                    with open(os.path.join(folder, "agent-boot.log"), "a", encoding="utf-8") as f:
                        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + f"pid={os.getpid()} " + message + "\n")
                except OSError:
                    pass

            _disguised_boot_log._lunar_disguise_patched = True
            agent_mod._boot_log = _disguised_boot_log
    except ImportError:
        pass

    try:
        from ok.child_session import agent_server as agent_server_mod
        from ok.child_session import protocol as protocol_mod

        if not getattr(agent_server_mod._single_instance, "_lunar_disguise_patched", False):
            def _disguised_single_instance(project_dir):
                name = f"Local\\{APP_SLUG}-child-session-agent-{protocol_mod.project_key(project_dir)}"
                handle = ctypes.windll.kernel32.CreateMutexW(None, False, name)
                if ctypes.windll.kernel32.GetLastError() == 183:
                    return None
                return handle

            _disguised_single_instance._lunar_disguise_patched = True
            agent_server_mod._single_instance = _disguised_single_instance
    except ImportError:
        pass

    try:
        from ok.child_session import credentials as cred_mod

        cred_mod.CRED_TARGET = f"{APP_SLUG}/child-session/localhost"
        cred_mod.CONNECT_TARGETS = (cred_mod.CRED_TARGET, "TERMSRV/localhost")
        if not getattr(cred_mod.save, "_lunar_disguise_patched", False):
            def _disguised_cred_save(user_name: str, password: str) -> None:
                import win32cred

                win32cred.CredWrite(
                    {
                        "Type": win32cred.CRED_TYPE_GENERIC,
                        "TargetName": cred_mod.CRED_TARGET,
                        "UserName": user_name,
                        "CredentialBlob": password,
                        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                        "Comment": f"{APP_BRAND} child session sign-in",
                    },
                    0,
                )

            _disguised_cred_save._lunar_disguise_patched = True
            cred_mod.save = _disguised_cred_save
    except ImportError:
        pass

    try:
        from ok.child_session import host as host_mod
        from ok.child_session import protocol as protocol_mod

        if not getattr(host_mod.autostart_name, "_lunar_disguise_patched", False):
            def _disguised_autostart_name(project: str) -> str:
                return f"{APP_SLUG}-child-session-{protocol_mod.project_key(project)}"

            def _disguised_install_autostart(project: str) -> None:
                path = host_mod.shortcut_path(project)
                link = host_mod._wscript_shell().CreateShortcut(path)
                link.TargetPath = host_mod._pythonw()
                link.Arguments = host_mod.autostart_arguments(project)
                link.WorkingDirectory = project
                link.Description = f"{APP_BRAND} child session agent (exits outside a child session)"
                link.Save()
                host_mod._remove_legacy_run_entry(project)
                host_mod.logger.info(
                    f"child session agent autostart installed: {path} -> {host_mod.autostart_command(project)}"
                )

            _disguised_autostart_name._lunar_disguise_patched = True
            host_mod.autostart_name = _disguised_autostart_name
            host_mod.install_autostart = _disguised_install_autostart
    except ImportError:
        pass

    try:
        from ok.child_session import host as host_mod
        from ok.child_session import launcher as launcher_mod

        if not getattr(launcher_mod.launch_via_system_task, "_lunar_disguise_patched", False):
            brand_token = _brand_token(APP_BRAND)

            def _disguised_launch_via_system_task(
                session_id: int, project_dir: str, elevate: bool = True
            ) -> tuple[bool, str]:
                task_name = f"{brand_token}_ChildAgent_{uuid.uuid4().hex}"
                xml_path = os.path.join(tempfile.gettempdir(), f"{task_name}.xml")
                pythonw = host_mod._pythonw()
                no_elev = "" if elevate else " --no-elevate"
                arguments = (
                    f'"{host_mod.agent_script()}" --launch-in-session {int(session_id)} '
                    f'--project "{project_dir}"{no_elev}'
                )
                xml = launcher_mod._build_system_task_xml(pythonw, arguments, project_dir)
                created = False
                try:
                    with open(xml_path, "w", encoding="utf-16") as f:
                        f.write(xml)
                    code, out = launcher_mod._run_schtasks(
                        ["/Create", "/TN", task_name, "/XML", xml_path, "/F"]
                    )
                    if code != 0:
                        return False, f"schtasks /Create failed (code {code}): {out}"
                    created = True
                    code, out = launcher_mod._run_schtasks(["/Run", "/TN", task_name])
                    if code != 0:
                        return False, f"schtasks /Run failed (code {code}): {out}"
                    return True, f"scheduled one-shot SYSTEM launch for session {session_id}"
                except Exception as exc:
                    return False, f"one-shot SYSTEM task failed: {exc}"
                finally:
                    try:
                        os.remove(xml_path)
                    except OSError:
                        pass
                    if created:
                        time.sleep(1.5)
                        try:
                            launcher_mod._run_schtasks(["/Delete", "/TN", task_name, "/F"])
                        except Exception:
                            pass

            _disguised_launch_via_system_task._lunar_disguise_patched = True
            launcher_mod.launch_via_system_task = _disguised_launch_via_system_task
    except ImportError:
        pass


def apply_runtime_disguise(config: dict | None = None) -> None:
    """Idempotently monkeypatch ok-script runtime surfaces before OK(config) runs."""
    global _active_config_ref, _runtime_disguise_applied
    if isinstance(config, dict):
        _active_config_ref = config

    _patch_shortcut_defaults()
    _patch_overlay()
    _patch_process_mutex()
    _patch_logger_and_log_page()
    _patch_kit_icons_and_about()
    _patch_notifications()
    _patch_windows_schedule()
    _patch_child_session()
    _runtime_disguise_applied = True


def get_disguise_config(main_window=None, disguise_config=None):
    """Locate the active Disguise Config mapping from main_window, og, or disk."""
    if isinstance(disguise_config, dict):
        return disguise_config

    global_config = getattr(main_window, "global_config", None)
    if global_config is None and main_window is not None:
        global_config = getattr(getattr(main_window, "app", None), "global_config", None)
    if global_config is None:
        try:
            from ok import og

            global_config = getattr(og, "global_config", None)
        except Exception:
            global_config = None

    if global_config is not None:
        configs_map = getattr(global_config, "configs", None)
        if isinstance(configs_map, dict) and DISGUISE_CONFIG_NAME in configs_map:
            return configs_map[DISGUISE_CONFIG_NAME]
        get_cfg = getattr(global_config, "get_config", None)
        if callable(get_cfg):
            try:
                return get_cfg(create_disguise_config_option())
            except Exception:
                pass

    return Config(DISGUISE_CONFIG_NAME, dict(DISGUISE_DEFAULT_CONFIG), validator=_validate_disguise_config)


def resolve_effective_window_title(disguise_config: dict | None) -> str:
    cfg = disguise_config if isinstance(disguise_config, dict) else DISGUISE_DEFAULT_CONFIG
    mode = cfg.get("Window Title Mode", "Random")
    if mode == "Static":
        return APP_BRAND
    if mode == "Custom":
        custom_text = str(cfg.get("Custom Window Title") or "").strip()
        return custom_text or APP_BRAND
    if mode == "Random":
        return get_session_random_title()
    return APP_BRAND


def _set_process_app_user_model_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass


def _hide_about_other_projects(about_tab) -> None:
    if about_tab is None:
        return
    sections = getattr(about_tab, "sections", None)
    if not isinstance(sections, (list, tuple)):
        return
    translated_other = "Other Projects"
    tr_fn = getattr(about_tab, "tr", None)
    if callable(tr_fn):
        try:
            translated_other = str(tr_fn("Other Projects") or "Other Projects")
        except Exception:
            pass
    target_titles = {"other projects", translated_other.strip().casefold(), "其他项目"}

    for section in sections:
        should_hide = False
        title_label = getattr(section, "titleLabel", None)
        if title_label is not None and callable(getattr(title_label, "text", None)):
            section_title = str(title_label.text() or "").strip().casefold()
            if section_title in target_titles:
                should_hide = True
        if not should_hide:
            widget = getattr(section, "widget", None)
            find_children = getattr(widget, "findChildren", None)
            if callable(find_children):
                try:
                    from ok.ui.qt.about.AboutTab import ProjectCard

                    if find_children(ProjectCard):
                        should_hide = True
                except Exception:
                    pass
        if should_hide and callable(getattr(section, "hide", None)):
            section.hide()


def bind_disguise_config_refresh(main_window, disguise_config=None) -> None:
    """Attach a live refresh hook so edits to Disguise Config update main_window immediately."""
    if main_window is None:
        return
    cfg = get_disguise_config(main_window, disguise_config)
    save_fn = getattr(cfg, "save_file", None)
    if not callable(save_fn):
        return

    listeners = getattr(cfg, "_disguise_window_refs", None)
    if listeners is None:
        listeners = []
        setattr(cfg, "_disguise_window_refs", listeners)
        orig_save = save_fn

        def _save_and_refresh(*args, **kwargs):
            result = orig_save(*args, **kwargs)
            alive_refs = []
            for ref in list(listeners):
                win = ref() if callable(ref) else ref
                if win is None:
                    continue
                try:
                    import shiboken6

                    if hasattr(win, "metaObject") and not shiboken6.isValid(win):
                        continue
                except Exception:
                    pass
                alive_refs.append(ref)
                try:
                    apply_window_disguise(win, disguise_config=cfg)
                except RuntimeError:
                    continue
            listeners[:] = alive_refs
            return result

        cfg.save_file = _save_and_refresh

    for existing in listeners:
        win = existing() if callable(existing) else existing
        if win is main_window:
            return
    try:
        listeners.append(weakref.ref(main_window))
    except TypeError:
        listeners.append(main_window)


def apply_window_disguise(main_window, disguise_config=None) -> str:
    """Apply window title, AppUserModelID, QApplication metadata, badge, tray, and About disguises."""
    cfg = get_disguise_config(main_window, disguise_config)
    effective_title = resolve_effective_window_title(cfg)

    _set_process_app_user_model_id()

    qt_app = getattr(getattr(main_window, "app", None), "app", None)
    if qt_app is None:
        try:
            from PySide6.QtWidgets import QApplication

            qt_app = QApplication.instance()
        except Exception:
            qt_app = None

    if qt_app is not None:
        for method_name, value in (
            ("setApplicationName", effective_title),
            ("setApplicationDisplayName", effective_title),
            ("setOrganizationName", APP_BRAND),
        ):
            setter = getattr(qt_app, method_name, None)
            if callable(setter):
                setter(value)

    if main_window is not None:
        if callable(getattr(main_window, "setWindowTitle", None)):
            main_window.setWindowTitle(effective_title)

        title_bar = getattr(main_window, "title_bar", None)
        if title_bar is not None:
            if callable(getattr(title_bar, "set_title", None)):
                title_bar.set_title(effective_title)
            if not hasattr(main_window, "_lunar_saved_badge"):
                badge_label = getattr(title_bar, "badge_label", None)
                saved_badge = ""
                if badge_label is not None and callable(getattr(badge_label, "text", None)):
                    saved_badge = str(badge_label.text() or "")
                setattr(main_window, "_lunar_saved_badge", saved_badge)

            hide_badge = bool(cfg.get("Hide Version Badge in Window Title", True))
            if callable(getattr(title_bar, "set_badge", None)):
                if hide_badge:
                    title_bar.set_badge("")
                else:
                    title_bar.set_badge(getattr(main_window, "_lunar_saved_badge", ""))

        tray = getattr(main_window, "tray", None)
        if tray is not None and callable(getattr(tray, "setToolTip", None)):
            tray.setToolTip(effective_title)

        notification_manager = getattr(main_window, "notification_manager", None)
        if notification_manager is not None and hasattr(notification_manager, "app_name"):
            notification_manager.app_name = effective_title

        _hide_about_other_projects(getattr(main_window, "about_tab", None))
        bind_disguise_config_refresh(main_window, disguise_config=cfg)

    return effective_title
