import ctypes
import os
import time
from ctypes import wintypes

from ok.device.capture_methods.base import BaseCaptureMethod
from ok.device.interaction_methods.base import BaseInteraction
from ok.device.interaction_methods.pynput import PynputInteraction
from ok.util.logger import Logger
from ok.util.process import is_admin

logger = Logger.get_logger(__name__)

_FALLBACK_MOONLIGHT_CONFIG = {
    'Game Language': 'zh_CN',
    'Auto Switch Absolute Mouse': True,
    'Restore Relative Mouse On Stop': False,
    'Stream Compression Tolerance': True,
}

EXTRA_MOUSE_BUTTONS = {
    'x1': 'x1',
    'mouse4': 'x1',
    'xbutton1': 'x1',
    'x2': 'x2',
    'mouse5': 'x2',
    'xbutton2': 'x2',
}

MAX_CENTER_CLIP_DIMENSION = 64
CLIPBOARD_OPEN_TIMEOUT = 0.2
CLIPBOARD_OPEN_RETRY_DELAY = 0.01

GMEM_MOVEABLE = 0x0002
CF_UNICODETEXT = 13
HWND_MESSAGE = ctypes.c_void_p(-3 & ((1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1)).value
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION_CLASS = 20


class _TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [('TokenIsElevated', wintypes.DWORD)]


if os.name == 'nt':
    _user32 = ctypes.WinDLL('user32', use_last_error=True)
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)

    _user32.GetClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
    _user32.GetClipCursor.restype = wintypes.BOOL

    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    _user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
    ]
    _user32.CreateWindowExW.restype = ctypes.c_void_p

    _user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    _user32.DestroyWindow.restype = wintypes.BOOL

    _user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    _user32.OpenClipboard.restype = wintypes.BOOL

    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL

    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL

    _user32.CountClipboardFormats.argtypes = []
    _user32.CountClipboardFormats.restype = ctypes.c_int

    _user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    _user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = ctypes.c_void_p

    _user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p

    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p

    _kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalFree.restype = ctypes.c_void_p

    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p

    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = ctypes.c_void_p

    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _advapi32.OpenProcessToken.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.OpenProcessToken.restype = wintypes.BOOL

    _advapi32.GetTokenInformation.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.GetTokenInformation.restype = wintypes.BOOL
else:
    _user32 = None
    _kernel32 = None
    _advapi32 = None


def get_moonlight_config() -> dict:
    """Read live Moonlight configuration, falling back to defaults when unavailable."""
    try:
        from src.moonlight_config import get_moonlight_config as _repo_get_moonlight_config
        cfg = _repo_get_moonlight_config()
        if isinstance(cfg, dict):
            merged = dict(_FALLBACK_MOONLIGHT_CONFIG)
            merged.update(cfg)
            return merged
    except Exception:
        pass
    return dict(_FALLBACK_MOONLIGHT_CONFIG)


def is_hwnd_elevated(hwnd: int) -> bool:
    """Passively check whether ``hwnd`` belongs to an elevated process."""
    if os.name != 'nt' or not hwnd or _user32 is None:
        return False
    proc_handle = None
    token_handle = ctypes.c_void_p()
    try:
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if not pid.value:
            return False
        proc_handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not proc_handle:
            return False
        if not _advapi32.OpenProcessToken(proc_handle, TOKEN_QUERY, ctypes.byref(token_handle)):
            return False
        elevation = _TOKEN_ELEVATION()
        ret_len = wintypes.DWORD(0)
        if not _advapi32.GetTokenInformation(
            token_handle,
            TOKEN_ELEVATION_CLASS,
            ctypes.byref(elevation),
            ctypes.sizeof(elevation),
            ctypes.byref(ret_len),
        ):
            return False
        return bool(elevation.TokenIsElevated)
    except Exception:
        return False
    finally:
        if token_handle.value:
            _kernel32.CloseHandle(token_handle)
        if proc_handle:
            _kernel32.CloseHandle(proc_handle)


def get_clip_cursor_rect() -> tuple[int, int, int, int] | None:
    """Return the current Win32 ``GetClipCursor`` screen rectangle ``(left, top, right, bottom)``."""
    if os.name != 'nt' or _user32 is None:
        return None
    rect = wintypes.RECT()
    try:
        if not _user32.GetClipCursor(ctypes.pointer(rect)):
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception as exc:
        logger.debug(f'GetClipCursor failed: {exc}')
        return None


def _open_clipboard_with_retry(owner_hwnd=None) -> bool:
    if os.name != 'nt' or _user32 is None:
        return False
    deadline = time.monotonic() + CLIPBOARD_OPEN_TIMEOUT
    while True:
        if _user32.OpenClipboard(owner_hwnd):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(CLIPBOARD_OPEN_RETRY_DELAY)


def read_clipboard_snapshot() -> tuple[str, str | None]:
    """Snapshot the host clipboard before temporary paste injection.

    Returns:
        ``('text', text_value)`` when ``CF_UNICODETEXT`` was present,
        ``('empty', None)`` when the clipboard contained zero formats, or
        ``('unavailable', None)`` when non-text data was present or clipboard access failed.
    """
    if os.name != 'nt' or _user32 is None:
        return 'unavailable', None
    if not _open_clipboard_with_retry(None):
        return 'unavailable', None
    try:
        if _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            handle = _user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return 'text', ''
            locked = _kernel32.GlobalLock(handle)
            if not locked:
                return 'unavailable', None
            try:
                return 'text', ctypes.wstring_at(locked)
            finally:
                _kernel32.GlobalUnlock(handle)
        if _user32.CountClipboardFormats() == 0:
            return 'empty', None
        return 'unavailable', None
    except Exception as exc:
        logger.debug(f'read_clipboard_snapshot failed: {exc}')
        return 'unavailable', None
    finally:
        _user32.CloseClipboard()


def write_clipboard_text(text: str) -> bool:
    """Write ``text`` as UTF-16LE ``CF_UNICODETEXT`` onto the host Windows clipboard."""
    if os.name != 'nt' or _user32 is None:
        return False
    text_str = str(text)
    owner = _user32.CreateWindowExW(
        0, 'STATIC', None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None
    )
    try:
        if not _open_clipboard_with_retry(owner or None):
            return False
        try:
            if not _user32.EmptyClipboard():
                return False
            encoded = text_str.encode('utf-16-le') + b'\x00\x00'
            hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
            if not hmem:
                return False
            locked = _kernel32.GlobalLock(hmem)
            if not locked:
                _kernel32.GlobalFree(hmem)
                return False
            try:
                ctypes.memmove(locked, encoded, len(encoded))
            finally:
                _kernel32.GlobalUnlock(hmem)
            if not _user32.SetClipboardData(CF_UNICODETEXT, hmem):
                _kernel32.GlobalFree(hmem)
                return False
            return True
        finally:
            _user32.CloseClipboard()
    except Exception as exc:
        logger.error(f'write_clipboard_text failed: {exc}')
        return False
    finally:
        if owner:
            _user32.DestroyWindow(owner)


def clear_clipboard() -> bool:
    """Clear the host clipboard back to empty."""
    if os.name != 'nt' or _user32 is None:
        return False
    owner = _user32.CreateWindowExW(
        0, 'STATIC', None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None
    )
    try:
        if not _open_clipboard_with_retry(owner or None):
            return False
        try:
            return bool(_user32.EmptyClipboard())
        finally:
            _user32.CloseClipboard()
    except Exception:
        return False
    finally:
        if owner:
            _user32.DestroyWindow(owner)


class MoonlightInteraction(PynputInteraction):
    """Foreground interaction backend tailored for Moonlight (``SDL_app``) streaming.

    Handles:
    - Passive detection of SDL's center-clipped relative mouse mode via ``GetClipCursor``
      and automatic switching to Moonlight's Remote Desktop / Absolute Mouse Mode via
      ``Ctrl+Alt+Shift+M`` before 2D ``(x, y)`` pointer positioning.
    - Position-independent ``click(move=False)`` for fast combat inputs without cursor moves.
    - ``int`` key coercion (``1..4`` party switch keys) and ``x1``/``x2`` mouse buttons.
    - Unicode/CJK text entry via host clipboard + ``Ctrl+Alt+Shift+V`` (``KeyComboPasteText``
      -> ``LiSendUtf8TextEvent``) with host clipboard preservation.
    """

    FOCUS_POLL_ATTEMPTS = 6
    FOCUS_POLL_INTERVAL = 0.05
    FOCUS_SETTLE_DELAY = 0.05
    MODE_SWITCH_POLL_ATTEMPTS = 4
    MODE_SWITCH_POLL_INTERVAL = 0.025
    PASTE_PRE_COMBO_DELAY = 0.02
    PASTE_POST_COMBO_DELAY = 0.08

    def __init__(self, capture: BaseCaptureMethod, hwnd_window):
        BaseInteraction.__init__(self, capture)
        self.hwnd_window = hwnd_window
        self.check_clickable = True
        self._switched_to_absolute = False

        hwnd = getattr(hwnd_window, 'hwnd', 0) if hwnd_window is not None else 0
        if hwnd and not is_admin() and is_hwnd_elevated(hwnd):
            logger.warning(
                'Target Moonlight window is running elevated while OK-WW is non-elevated; '
                'Windows UIPI may block foreground input.'
            )

    def _get_config(self) -> dict:
        return get_moonlight_config()

    def _client_screen_geometry(self) -> tuple[int, int, int, int]:
        client_w = int(
            getattr(self.hwnd_window, 'width', 0)
            or getattr(self.capture, 'width', 0)
            or 0
        )
        client_h = int(
            getattr(self.hwnd_window, 'height', 0)
            or getattr(self.capture, 'height', 0)
            or 0
        )
        if self.capture is not None and hasattr(self.capture, 'get_abs_cords'):
            client_x, client_y = self.capture.get_abs_cords(0, 0)
        else:
            client_x = int(getattr(self.hwnd_window, 'x', 0) or 0)
            client_y = int(getattr(self.hwnd_window, 'y', 0) or 0)
        return int(client_x), int(client_y), client_w, client_h

    def is_cursor_center_clipped(self) -> bool:
        """Return True when SDL has locked the OS cursor to a small box around the client center."""
        if not self.clickable():
            return False

        client_x, client_y, client_w, client_h = self._client_screen_geometry()
        if client_w <= MAX_CENTER_CLIP_DIMENSION or client_h <= MAX_CENTER_CLIP_DIMENSION:
            return False

        clip = get_clip_cursor_rect()
        if clip is None:
            return False

        left, top, right, bottom = clip
        clip_w = right - left
        clip_h = bottom - top
        if clip_w < 0 or clip_h < 0:
            return False
        if clip_w > MAX_CENTER_CLIP_DIMENSION or clip_h > MAX_CENTER_CLIP_DIMENSION:
            return False
        if clip_w >= client_w * 0.25 or clip_h >= client_h * 0.25:
            return False

        if (
            left < client_x - 8
            or right > client_x + client_w + 8
            or top < client_y - 8
            or bottom > client_y + client_h + 8
        ):
            return False

        clip_cx = (left + right) / 2.0
        clip_cy = (top + bottom) / 2.0
        client_cx = client_x + client_w / 2.0
        client_cy = client_y + client_h / 2.0
        tol_x = max(float(MAX_CENTER_CLIP_DIMENSION), client_w * 0.2)
        tol_y = max(float(MAX_CENTER_CLIP_DIMENSION), client_h * 0.2)
        return abs(clip_cx - client_cx) <= tol_x and abs(clip_cy - client_cy) <= tol_y

    def _send_ctrl_alt_shift_combo(self, key_char: str) -> None:
        from pynput import keyboard

        kb = keyboard.Controller()
        modifiers = (keyboard.Key.ctrl_l, keyboard.Key.alt_l, keyboard.Key.shift_l)
        for mod in modifiers:
            kb.press(mod)
        time.sleep(0.01)
        try:
            target = str(key_char).lower()
            kb.press(target)
            time.sleep(0.02)
            kb.release(target)
            time.sleep(0.01)
        finally:
            for mod in reversed(modifiers):
                try:
                    kb.release(mod)
                except Exception:
                    pass

    def _ensure_absolute_mouse_mode(self) -> bool:
        """Switch Moonlight out of relative mouse capture via ``Ctrl+Alt+Shift+M`` if needed."""
        if not self.clickable():
            return False
        if not self.is_cursor_center_clipped():
            return True

        cfg = self._get_config()
        if not bool(cfg.get('Auto Switch Absolute Mouse', True)):
            return False

        logger.info('Moonlight cursor is center-clipped (relative mode); toggling absolute mouse mode (Ctrl+Alt+Shift+M)')
        self._send_ctrl_alt_shift_combo('m')
        self._switched_to_absolute = True

        for _ in range(self.MODE_SWITCH_POLL_ATTEMPTS):
            time.sleep(self.MODE_SWITCH_POLL_INTERVAL)
            if not self.is_cursor_center_clipped():
                break
        return True

    def _bring_hwnd_to_front(self) -> bool:
        """Activate the Moonlight window, using an Alt tap if Windows blocks SetForegroundWindow."""
        if self.hwnd_window is None:
            return False
        if self.hwnd_window.is_foreground():
            return True
        if self.hwnd_window.bring_to_front() and self.hwnd_window.is_foreground():
            return True

        # Windows ForegroundLockTimeout blocks SetForegroundWindow from background
        # threads unless the calling process recently injected keyboard input.
        try:
            from pynput import keyboard
            kb = keyboard.Controller()
            kb.press(keyboard.Key.alt)
            kb.release(keyboard.Key.alt)
        except Exception as exc:
            logger.debug(f'Alt tap before bring_to_front failed: {exc}')

        self.hwnd_window.bring_to_front()
        for _ in range(self.FOCUS_POLL_ATTEMPTS):
            if self.hwnd_window.is_foreground():
                return True
            time.sleep(self.FOCUS_POLL_INTERVAL)
        return bool(self.hwnd_window.is_foreground())

    def _nudge_cursor_for_frame(self) -> None:
        """Nudge cursor by 1px inside client area so static Moonlight streams emit a fresh WGC frame."""
        if not self.clickable() or self.capture is None or self.is_cursor_center_clipped():
            return
        client_x, client_y, client_w, client_h = self._client_screen_geometry()
        if client_w <= 4 or client_h <= 4:
            return
        try:
            from pynput import mouse
            mc = mouse.Controller()
            cur_x, cur_y = mc.position
            if client_x < cur_x < client_x + client_w - 2 and client_y < cur_y < client_y + client_h - 2:
                base_x, base_y = int(cur_x), int(cur_y)
            else:
                base_x, base_y = int(client_x + client_w // 2), int(client_y + client_h // 2)
            mc.position = (base_x + 1, base_y)
            time.sleep(0.01)
            mc.position = (base_x, base_y)
        except Exception as exc:
            logger.debug(f'Cursor nudge for WGC frame failed: {exc}')

    def on_run(self):
        if self.hwnd_window is not None:
            self._bring_hwnd_to_front()
            time.sleep(self.FOCUS_SETTLE_DELAY)
        self._ensure_absolute_mouse_mode()
        self._nudge_cursor_for_frame()

    def on_destroy(self):
        cfg = self._get_config()
        if (
            self._switched_to_absolute
            and bool(cfg.get('Restore Relative Mouse On Stop', False))
            and self.clickable()
            and not self.is_cursor_center_clipped()
        ):
            logger.info('Restoring Moonlight relative mouse mode on stop (Ctrl+Alt+Shift+M)')
            self._send_ctrl_alt_shift_combo('m')
            self._switched_to_absolute = False

    @staticmethod
    def _is_extra_mouse_button(key) -> bool:
        if key is None:
            return False
        return str(key).strip().lower() in EXTRA_MOUSE_BUTTONS

    def get_mouse_button(self, key):
        from pynput import mouse

        normalized = str(key).strip().lower() if key is not None else 'left'
        extra = EXTRA_MOUSE_BUTTONS.get(normalized)
        if extra == 'x1':
            return mouse.Button.x1
        if extra == 'x2':
            return mouse.Button.x2
        if normalized == 'right':
            return mouse.Button.right
        if normalized == 'middle':
            return mouse.Button.middle
        return mouse.Button.left

    def _parse_key(self, key):
        from pynput import keyboard

        key_str = str(key)
        key_lower = key_str.lower()
        if len(key_lower) == 4 and key_lower.startswith('num') and key_lower[3].isdigit():
            return keyboard.KeyCode.from_vk(0x60 + int(key_lower[3]))
        target_name = self.KEY_MAP.get(key_lower, key_lower)
        try:
            return keyboard.Key[target_name]
        except KeyError:
            return key_str

    def _key_controller(self, key):
        key_str = str(key)
        if self._is_extra_mouse_button(key_str):
            from pynput import mouse
            return mouse.Controller(), self.get_mouse_button(key_str)
        from pynput import keyboard
        return keyboard.Controller(), self._parse_key(key_str)

    def send_key(self, key, down_time=0.01):
        key_str = str(key)
        BaseInteraction.send_key(self, key_str, down_time)
        if not self.clickable():
            logger.error(f"can't press {key_str}, because capture is not clickable")
            return

        controller, parsed_key = self._key_controller(key_str)
        controller.press(parsed_key)
        time.sleep(max(float(down_time), 0.0))
        controller.release(parsed_key)

    def send_key_down(self, key):
        key_str = str(key)
        if not self.clickable():
            logger.error(f"can't press {key_str}, because capture is not clickable")
            return

        controller, parsed_key = self._key_controller(key_str)
        controller.press(parsed_key)

    def send_key_up(self, key):
        key_str = str(key)
        if not self.clickable():
            logger.error(f"can't release {key_str}, because capture is not clickable")
            return

        controller, parsed_key = self._key_controller(key_str)
        controller.release(parsed_key)

    def move(self, x, y):
        from pynput import mouse

        if not self.clickable():
            return
        self._ensure_absolute_mouse_mode()
        abs_x, abs_y = self.capture.get_abs_cords(x, y)
        mouse.Controller().position = (int(abs_x), int(abs_y))

    def click(self, x=-1, y=-1, move_back=False, name=None, down_time=0.01, move=True, key='left'):
        from pynput import mouse

        BaseInteraction.click(self, x, y, name=name)
        if not self.clickable():
            logger.info('window in background, not clickable')
            return

        controller = mouse.Controller()
        should_move = bool(move) and x != -1 and y != -1
        current_pos = controller.position if (move_back and should_move) else None

        if should_move:
            self._ensure_absolute_mouse_mode()
            abs_x, abs_y = self.capture.get_abs_cords(x, y)
            logger.debug(f'{key}_click {(abs_x, abs_y)}')
            controller.position = (int(abs_x), int(abs_y))
            time.sleep(0.02)

        button = self.get_mouse_button(key)
        controller.press(button)
        time.sleep(max(float(down_time), 0.0))
        controller.release(button)

        # In WM_WINDOWED mode when Moonlight's cursor capture was inactive, the very
        # first click inside SDL_app is consumed by Moonlight to activate capture and
        # engage SDL relative-mouse center clipping rather than reaching the guest.
        if should_move and not self._switched_to_absolute and self.is_cursor_center_clipped():
            if self._ensure_absolute_mouse_mode():
                abs_x, abs_y = self.capture.get_abs_cords(x, y)
                controller.position = (int(abs_x), int(abs_y))
                time.sleep(0.02)
                controller.press(button)
                time.sleep(max(float(down_time), 0.0))
                controller.release(button)

        if current_pos is not None:
            controller.position = current_pos

    def mouse_down(self, x=-1, y=-1, name=None, key='left'):
        from pynput import mouse

        if not self.clickable():
            logger.info('window in background, not clickable')
            return

        controller = mouse.Controller()
        if x != -1 and y != -1:
            self._ensure_absolute_mouse_mode()
            abs_x, abs_y = self.capture.get_abs_cords(x, y)
            logger.debug(f'mouse_down {(abs_x, abs_y)}')
            controller.position = (int(abs_x), int(abs_y))
            time.sleep(0.02)

        controller.press(self.get_mouse_button(key))

    def mouse_up(self, key='left'):
        from pynput import mouse

        if not self.clickable():
            logger.info('window in background, not clickable')
            return

        mouse.Controller().release(self.get_mouse_button(key))

    def scroll(self, x, y, scroll_amount):
        from pynput import mouse

        if not self.clickable() or scroll_amount == 0:
            return
        sign = 1 if scroll_amount > 0 else -1
        logger.debug(f'moonlight scroll {x}, {y}, {scroll_amount}')
        if x != -1 and y != -1:
            self.move(x, y)
            time.sleep(0.01)

        controller = mouse.Controller()
        for _ in range(abs(int(scroll_amount))):
            controller.scroll(0, sign)
            time.sleep(0.005)
        time.sleep(0.02)

    def swipe(self, x1, y1, x2, y2, duration, settle_time=0):
        from pynput import mouse

        if not self.clickable():
            logger.info('window in background, not clickable')
            return

        self._ensure_absolute_mouse_mode()
        sx1, sy1 = self.capture.get_abs_cords(x1, y1)
        sx2, sy2 = self.capture.get_abs_cords(x2, y2)

        controller = mouse.Controller()
        controller.position = (int(sx1), int(sy1))
        time.sleep(0.1)

        button = self.get_mouse_button('left')
        controller.press(button)
        try:
            duration_sec = max(float(duration), 0.0) / 1000.0
            steps = max(int(round(duration_sec / 0.02)), 1)
            step_sleep = (duration_sec / steps) if duration_sec > 0 else 0.01
            dx = sx2 - sx1
            dy = sy2 - sy1
            for i in range(1, steps + 1):
                nx = int(round(sx1 + dx * i / steps))
                ny = int(round(sy1 + dy * i / steps))
                controller.position = (nx, ny)
                time.sleep(step_sleep)
            if settle_time and settle_time > 0:
                time.sleep(float(settle_time))
        finally:
            controller.release(button)

    def input_text(self, text):
        """Send Unicode/CJK text via host clipboard + Moonlight ``Ctrl+Alt+Shift+V``."""
        if text is None:
            return
        text_str = str(text)
        if not text_str:
            return
        if not self.clickable():
            logger.error("can't input_text because capture is not clickable")
            return

        snapshot_kind, saved_text = read_clipboard_snapshot()
        try:
            if not write_clipboard_text(text_str):
                logger.error('input_text failed to write text to host clipboard')
                return
            time.sleep(self.PASTE_PRE_COMBO_DELAY)
            self._send_ctrl_alt_shift_combo('v')
            time.sleep(self.PASTE_POST_COMBO_DELAY)
        finally:
            try:
                if snapshot_kind == 'text' and saved_text is not None:
                    write_clipboard_text(saved_text)
                elif snapshot_kind == 'empty':
                    clear_clipboard()
            except Exception as exc:
                logger.debug(f'input_text clipboard restore failed: {exc}')
