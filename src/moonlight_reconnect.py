import ctypes
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

MOONLIGHT_HOSTS_REG_KEY = r'Software\Moonlight Game Streaming Project\Moonlight\hosts'
DEFAULT_MOONLIGHT_HOST = 'GPUPVTiny11'
DEFAULT_MOONLIGHT_APP = 'Desktop'
DISCONNECT_TITLE_RE = re.compile(
    r'会话已终止|连接已终止|连接断开|断开连接|connection\s+terminated|disconnected|stream\s+error',
    re.IGNORECASE,
)

_reconnect_lock = threading.Lock()


def find_sdl_stream_hwnd() -> int:
    """Return a visible top-level Moonlight SDL_app HWND if present, else 0."""
    try:
        user32 = ctypes.windll.user32
        hwnd = int(user32.FindWindowW('SDL_app', None) or 0)
        if hwnd and bool(user32.IsWindowVisible(hwnd)):
            return hwnd
    except Exception:
        pass
    return 0


def is_sdl_stream_open(hwnd_window=None) -> bool:
    """Return True if an active Moonlight SDL_app stream window is currently open."""
    if find_sdl_stream_hwnd():
        return True
    if hwnd_window is not None:
        if getattr(hwnd_window, 'hwnd_class', None) == 'SDL_app' and bool(getattr(hwnd_window, 'exists', False)):
            raw_hwnd = getattr(hwnd_window, 'hwnd', 0)
            if raw_hwnd:
                try:
                    user32 = ctypes.windll.user32
                    return bool(user32.IsWindow(int(raw_hwnd)) and user32.IsWindowVisible(int(raw_hwnd)))
                except Exception:
                    return True
    return False


def find_moonlight_exe(hwnd_window=None) -> str | None:
    """Locate Moonlight.exe on the host system."""
    candidates: list[str] = []
    if hwnd_window is not None:
        exe_path = getattr(hwnd_window, 'exe_full_path', None)
        if isinstance(exe_path, str) and exe_path.strip():
            candidates.append(exe_path.strip().strip('"'))

    which_path = shutil.which('Moonlight.exe')
    if which_path:
        candidates.append(which_path)

    candidates.extend([
        r'C:\Program Files\Moonlight Game Streaming\Moonlight.exe',
        os.path.expandvars(r'%ProgramFiles%\Moonlight Game Streaming\Moonlight.exe'),
        os.path.expandvars(r'%LOCALAPPDATA%\Programs\Moonlight Game Streaming\Moonlight.exe'),
    ])

    seen: set[str] = set()
    for candidate in candidates:
        if not candidate:
            continue
        norm = os.path.normcase(os.path.normpath(candidate))
        if norm in seen:
            continue
        seen.add(norm)
        if Path(candidate).is_file():
            return candidate
    return None


def _read_reg_str(winreg_mod, key, value_name: str) -> str:
    try:
        val, _ = winreg_mod.QueryValueEx(key, value_name)
        return str(val).strip() if val is not None else ''
    except OSError:
        return ''


def resolve_moonlight_host_and_app(
    preferred_host: str | None = None,
    preferred_app: str = DEFAULT_MOONLIGHT_APP,
) -> tuple[str, str]:
    """Read paired Moonlight host & app from HKCU registry, preferring non-local hosts with Desktop."""
    target_app = (preferred_app or DEFAULT_MOONLIGHT_APP).strip() or DEFAULT_MOONLIGHT_APP
    if isinstance(preferred_host, str) and preferred_host.strip():
        return preferred_host.strip(), target_app

    local_hostname = ''
    try:
        local_hostname = socket.gethostname().strip().casefold()
    except Exception:
        pass

    entries: list[tuple[str, list[str]]] = []
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MOONLIGHT_HOSTS_REG_KEY) as hosts_key:
            subkey_count = winreg.QueryInfoKey(hosts_key)[0]
            for idx in range(subkey_count):
                try:
                    sub_name = winreg.EnumKey(hosts_key, idx)
                    with winreg.OpenKey(hosts_key, sub_name) as host_key:
                        hostname = _read_reg_str(winreg, host_key, 'hostname')
                        if not hostname:
                            continue
                        apps: list[str] = []
                        try:
                            with winreg.OpenKey(host_key, 'apps') as apps_key:
                                app_count = winreg.QueryInfoKey(apps_key)[0]
                                for app_idx in range(app_count):
                                    try:
                                        app_sub = winreg.EnumKey(apps_key, app_idx)
                                        with winreg.OpenKey(apps_key, app_sub) as app_key:
                                            app_name = _read_reg_str(winreg, app_key, 'name')
                                            if app_name:
                                                apps.append(app_name)
                                    except OSError:
                                        continue
                        except OSError:
                            pass
                        entries.append((hostname, apps))
                except OSError:
                    continue
    except (ImportError, OSError):
        return DEFAULT_MOONLIGHT_HOST, target_app

    if not entries:
        return DEFAULT_MOONLIGHT_HOST, target_app

    def _score(entry: tuple[str, list[str]]) -> tuple[int, int, int, int]:
        host, apps = entry
        host_cf = host.casefold()
        is_remote = int(bool(local_hostname) and host_cf != local_hostname) if local_hostname else 1
        is_gpupv = int(host_cf == DEFAULT_MOONLIGHT_HOST.casefold() or 'gpupv' in host_cf)
        has_desktop = int(any(a.casefold() == target_app.casefold() for a in apps))
        has_any_app = int(bool(apps))
        return (is_remote, is_gpupv, has_desktop, has_any_app)

    best_host, best_apps = max(entries, key=_score)
    matched_app = next(
        (a for a in best_apps if a.casefold() == target_app.casefold()),
        target_app,
    )
    return best_host, matched_app


def _send_dismiss_keys_to_hwnd(hwnd: int) -> None:
    """Bring a Moonlight dialog HWND to front and send Enter/Space/Escape to dismiss modal prompt."""
    try:
        user32 = ctypes.windll.user32
        VK_MENU = 0x12
        VK_RETURN = 0x0D
        VK_SPACE = 0x20
        KEYEVENTF_KEYUP = 0x0002
        WM_KEYDOWN = 0x0100
        WM_KEYUP = 0x0101
        SW_RESTORE = 9

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        # Brief Alt tap satisfies Windows foreground lock when bringing dialog forward
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.08)

        if user32.GetForegroundWindow() == hwnd:
            user32.keybd_event(VK_RETURN, 0, 0, 0)
            user32.keybd_event(VK_RETURN, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.05)
            user32.keybd_event(VK_SPACE, 0, 0, 0)
            user32.keybd_event(VK_SPACE, 0, KEYEVENTF_KEYUP, 0)
        else:
            user32.PostMessageW(hwnd, WM_KEYDOWN, VK_RETURN, 0)
            user32.PostMessageW(hwnd, WM_KEYUP, VK_RETURN, 0)
            user32.PostMessageW(hwnd, WM_KEYDOWN, VK_SPACE, 0)
            user32.PostMessageW(hwnd, WM_KEYUP, VK_SPACE, 0)
    except Exception as exc:
        logger.warning(f'Failed dismissing Moonlight modal dialog hwnd={hwnd}: {exc}')


def dismiss_moonlight_disconnect_dialog() -> bool:
    """Detect and dismiss modal '会话已终止' / 'Connection terminated' dialogs on Moonlight's Qt UI."""
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        GW_OWNER = 4
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

        dialog_hwnds: list[int] = []
        qt_main_hwnds: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls_buf, 128)
            cls_name = cls_buf.value
            if cls_name == 'SDL_app' or not cls_name.startswith('Qt'):
                return True

            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if not pid.value:
                return True

            proc_handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            exe_name = ''
            if proc_handle:
                try:
                    path_buf = ctypes.create_unicode_buffer(520)
                    size = wintypes.DWORD(520)
                    if kernel32.QueryFullProcessImageNameW(proc_handle, 0, path_buf, ctypes.byref(size)):
                        exe_name = os.path.basename(path_buf.value).casefold()
                finally:
                    kernel32.CloseHandle(proc_handle)
            if exe_name != 'moonlight.exe':
                return True

            title_buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title_buf, 256)
            title = title_buf.value or ''

            owner = user32.GetWindow(hwnd, GW_OWNER)
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            width = max(0, rect.right - rect.left)
            height = max(0, rect.bottom - rect.top)

            if DISCONNECT_TITLE_RE.search(title) or owner != 0 or (0 < width < 850 and 0 < height < 520):
                dialog_hwnds.append(int(hwnd))
            else:
                qt_main_hwnds.append(int(hwnd))
            return True

        user32.EnumWindows(_enum_cb, 0)

        dismissed = False
        for hwnd in dialog_hwnds:
            logger.info(f'Dismissing Moonlight modal dialog hwnd={hwnd}')
            _send_dismiss_keys_to_hwnd(hwnd)
            dismissed = True

        # In Moonlight Qt Quick (QML), '会话已终止' is often an in-window QML Dialog overlay
        # inside the main Qt window rather than a separate Win32 HWND.
        if not dismissed and qt_main_hwnds:
            for hwnd in qt_main_hwnds:
                logger.info(f'Sending modal dismiss key to Moonlight Qt window hwnd={hwnd}')
                _send_dismiss_keys_to_hwnd(hwnd)
                dismissed = True

        if dismissed:
            time.sleep(0.25)
        return dismissed
    except Exception as exc:
        logger.warning(f'dismiss_moonlight_disconnect_dialog failed: {exc}')
        return False


def _refresh_hwnd_window(hwnd_window) -> None:
    if hwnd_window is None:
        return
    update_fn = getattr(hwnd_window, 'do_update_window_size', None)
    if callable(update_fn):
        try:
            update_fn()
        except Exception as exc:
            logger.debug(f'hwnd_window.do_update_window_size error: {exc}')


def ensure_moonlight_stream_connected(
    hwnd_window=None,
    timeout: float = 18.0,
    preferred_host: str | None = None,
    preferred_app: str = DEFAULT_MOONLIGHT_APP,
) -> bool:
    """Ensure Moonlight's SDL_app stream window is connected, auto-relaunching if disconnected."""
    if is_sdl_stream_open(hwnd_window):
        _refresh_hwnd_window(hwnd_window)
        return True

    with _reconnect_lock:
        if is_sdl_stream_open(hwnd_window):
            _refresh_hwnd_window(hwnd_window)
            return True

        moonlight_exe = find_moonlight_exe(hwnd_window)
        if not moonlight_exe:
            logger.error('Moonlight auto-reconnect failed: Moonlight.exe not found on host')
            return False

        dismiss_moonlight_disconnect_dialog()
        host, app = resolve_moonlight_host_and_app(
            preferred_host=preferred_host,
            preferred_app=preferred_app,
        )
        cmd = [moonlight_exe, 'stream', host, app]
        logger.info(f'Launching Moonlight stream auto-reconnect: {cmd}')
        try:
            subprocess.Popen(
                cmd,
                cwd=os.path.dirname(moonlight_exe) or None,
                close_fds=True,
            )
        except Exception as exc:
            logger.error(f'Failed to spawn Moonlight stream {cmd}: {exc}')
            return False

        deadline = time.monotonic() + max(1.0, float(timeout))
        while time.monotonic() < deadline:
            if is_sdl_stream_open(hwnd_window):
                time.sleep(0.4)
                _refresh_hwnd_window(hwnd_window)
                logger.info(f'Moonlight SDL_app stream connected ({host} / {app})')
                return True
            time.sleep(0.4)

        logger.error(f'Moonlight auto-reconnect timed out after {timeout}s waiting for SDL_app')
        return False
