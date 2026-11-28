import ctypes
import importlib
from unittest.mock import MagicMock, call, patch

import pytest
from pynput import keyboard, mouse

from ok.device.interaction_methods.pynput import PynputInteraction
from src.interaction import MoonlightInteraction
from src.interaction.MoonlightInteraction import MoonlightInteraction as DirectMoonlightInteraction

mi_mod = importlib.import_module('src.interaction.MoonlightInteraction')


class DummyHwndWindow:
    def __init__(self, x=320, y=180, width=1920, height=1080, foreground=True, hwnd=12345):
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self._foreground = foreground
        self.hwnd = hwnd
        self.bring_to_front_calls = 0

    def is_foreground(self):
        return self._foreground

    def bring_to_front(self):
        self.bring_to_front_calls += 1
        self._foreground = True
        return True


class DummyCapture:
    def __init__(self, hwnd_window: DummyHwndWindow):
        self.hwnd_window = hwnd_window
        self.width = hwnd_window.width
        self.height = hwnd_window.height

    def get_abs_cords(self, x, y):
        return self.hwnd_window.x + x, self.hwnd_window.y + y


@pytest.fixture
def fake_controllers():
    mouse_ctrl = MagicMock()
    mouse_ctrl.position = (500, 500)
    kb_ctrl = MagicMock()
    with (
        patch.object(mouse, 'Controller', return_value=mouse_ctrl),
        patch.object(keyboard, 'Controller', return_value=kb_ctrl),
        patch.object(mi_mod.time, 'sleep', return_value=None) as sleep_mock,
    ):
        yield mouse_ctrl, kb_ctrl, sleep_mock


def _make_interaction(foreground=True, x=320, y=180, width=1920, height=1080, hwnd=12345):
    win = DummyHwndWindow(x=x, y=y, width=width, height=height, foreground=foreground, hwnd=hwnd)
    cap = DummyCapture(win)
    return MoonlightInteraction(cap, win), win, cap


def test_reexport_and_init_is_pynput_subclass_with_no_false_admin_error():
    assert MoonlightInteraction is DirectMoonlightInteraction
    assert MoonlightInteraction.__name__ == 'MoonlightInteraction'

    win = DummyHwndWindow(hwnd=999)
    cap = DummyCapture(win)
    with (
        patch.object(mi_mod, 'is_admin', return_value=False),
        patch.object(mi_mod, 'is_hwnd_elevated', return_value=False),
        patch.object(mi_mod.logger, 'error') as err_log,
        patch.object(mi_mod.logger, 'warning') as warn_log,
    ):
        interaction = MoonlightInteraction(cap, win)

    assert isinstance(interaction, PynputInteraction)
    err_log.assert_not_called()
    warn_log.assert_not_called()


def test_init_warns_only_when_target_hwnd_is_elevated_and_process_not_admin():
    win = DummyHwndWindow(hwnd=999)
    cap = DummyCapture(win)
    with (
        patch.object(mi_mod, 'is_admin', return_value=False),
        patch.object(mi_mod, 'is_hwnd_elevated', return_value=True),
        patch.object(mi_mod.logger, 'warning') as warn_log,
    ):
        MoonlightInteraction(cap, win)

    warn_log.assert_called_once()


def test_win32_get_clip_cursor_rect_parses_ctypes_rect():
    fake_user32 = MagicMock()

    def fill_rect(rect_ptr):
        rect_ptr.contents.left = 1279
        rect_ptr.contents.top = 719
        rect_ptr.contents.right = 1281
        rect_ptr.contents.bottom = 721
        return 1

    fake_user32.GetClipCursor.side_effect = fill_rect
    with patch.object(mi_mod, '_user32', fake_user32):
        assert mi_mod.get_clip_cursor_rect() == (1279, 719, 1281, 721)

    fake_user32.GetClipCursor.side_effect = None
    fake_user32.GetClipCursor.return_value = 0
    with patch.object(mi_mod, '_user32', fake_user32):
        assert mi_mod.get_clip_cursor_rect() is None


def test_is_cursor_center_clipped_distinguishes_sdl_relative_vs_absolute():
    interaction, win, _ = _make_interaction(foreground=True, x=320, y=180, width=1920, height=1080)
    # Client center is (320 + 960, 180 + 540) = (1280, 720)

    # 1. SDL3 center lock rect (2x2 around client center) -> True
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(1279, 719, 1281, 721)):
        assert interaction.is_cursor_center_clipped() is True

    # 2. Full desktop rect (2560x1440) -> False
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)):
        assert interaction.is_cursor_center_clipped() is False

    # 3. Full client rect grab (1920x1080) -> False
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(320, 180, 2240, 1260)):
        assert interaction.is_cursor_center_clipped() is False

    # 4. Small box far away from center (e.g. top-left corner) -> False
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(330, 190, 332, 192)):
        assert interaction.is_cursor_center_clipped() is False

    # 5. Unfocused window -> False even if clip rect looks small
    win._foreground = False
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(1279, 719, 1281, 721)):
        assert interaction.is_cursor_center_clipped() is False


def test_ensure_absolute_mouse_mode_toggles_only_when_clipped_and_enabled(fake_controllers):
    _, kb_ctrl, _ = fake_controllers
    interaction, _, _ = _make_interaction(foreground=True)

    # Already unclipped -> returns True without sending Ctrl+Alt+Shift+M
    with (
        patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)),
        patch.object(mi_mod, 'get_moonlight_config', return_value={'Auto Switch Absolute Mouse': True}),
    ):
        assert interaction._ensure_absolute_mouse_mode() is True
        kb_ctrl.press.assert_not_called()
        assert interaction._switched_to_absolute is False

    # Clipped, but Auto Switch Absolute Mouse is False -> returns False without sending hotkey
    with (
        patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(1279, 719, 1281, 721)),
        patch.object(mi_mod, 'get_moonlight_config', return_value={'Auto Switch Absolute Mouse': False}),
    ):
        assert interaction._ensure_absolute_mouse_mode() is False
        kb_ctrl.press.assert_not_called()

    # Clipped and Auto Switch Absolute Mouse is True -> sends Ctrl+Alt+Shift+M and releases in reverse
    clip_states = [(1279, 719, 1281, 721), (0, 0, 2560, 1440)]
    with (
        patch.object(mi_mod, 'get_clip_cursor_rect', side_effect=clip_states),
        patch.object(mi_mod, 'get_moonlight_config', return_value={'Auto Switch Absolute Mouse': True}),
    ):
        assert interaction._ensure_absolute_mouse_mode() is True
        assert interaction._switched_to_absolute is True

    assert kb_ctrl.press.call_args_list == [
        call(keyboard.Key.ctrl_l),
        call(keyboard.Key.alt_l),
        call(keyboard.Key.shift_l),
        call('m'),
    ]
    assert kb_ctrl.release.call_args_list == [
        call('m'),
        call(keyboard.Key.shift_l),
        call(keyboard.Key.alt_l),
        call(keyboard.Key.ctrl_l),
    ]


def test_on_run_brings_to_front_and_switches_mode_and_on_destroy_restores(fake_controllers):
    mouse_ctrl, kb_ctrl, _ = fake_controllers
    interaction, win, _ = _make_interaction(foreground=False)

    with (
        patch.object(
            mi_mod,
            'get_clip_cursor_rect',
            side_effect=[
                (1279, 719, 1281, 721),  # _ensure_absolute_mouse_mode initial check
                (0, 0, 2560, 1440),      # poll after Ctrl+Alt+Shift+M
                (0, 0, 2560, 1440),      # _nudge_cursor_for_frame check
                (0, 0, 2560, 1440),      # on_destroy check
            ],
        ),
        patch.object(
            mi_mod,
            'get_moonlight_config',
            return_value={
                'Auto Switch Absolute Mouse': True,
                'Restore Relative Mouse On Stop': True,
            },
        ),
    ):
        interaction.on_run()
        assert win.bring_to_front_calls == 1
        assert interaction._switched_to_absolute is True
        assert call('m') in kb_ctrl.press.call_args_list
        assert mouse_ctrl.position == (500, 500)

        kb_ctrl.reset_mock()
        interaction.on_destroy()
        assert call('m') in kb_ctrl.press.call_args_list
        assert interaction._switched_to_absolute is False


def test_bring_hwnd_to_front_uses_alt_fallback_when_initial_set_foreground_blocked(fake_controllers):
    _, kb_ctrl, _ = fake_controllers
    interaction, win, _ = _make_interaction(foreground=False)

    attempts = {'count': 0}

    def stubborn_bring_to_front():
        attempts['count'] += 1
        if attempts['count'] >= 2:
            win._foreground = True
            return True
        return False

    win.bring_to_front = stubborn_bring_to_front

    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)):
        interaction.on_run()

    assert attempts['count'] == 2
    assert win.is_foreground() is True
    assert call(keyboard.Key.alt) in kb_ctrl.press.call_args_list
    assert call(keyboard.Key.alt) in kb_ctrl.release.call_args_list


def test_click_respects_move_false_vs_move_true_and_all_mouse_buttons(fake_controllers):
    mouse_ctrl, kb_ctrl, sleep_mock = fake_controllers
    interaction, _, _ = _make_interaction(foreground=True, x=320, y=180)

    # 1. Combat click with move=False (even when x, y != -1): must NOT move cursor or sleep 0.02s
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(1279, 719, 1281, 721)):
        interaction.click(960, 540, move=False, down_time=0.01, key='left')

    assert mouse_ctrl.position == (500, 500)  # unchanged
    kb_ctrl.press.assert_not_called()
    assert call(0.02) not in sleep_mock.call_args_list
    mouse_ctrl.press.assert_called_once_with(mouse.Button.left)
    mouse_ctrl.release.assert_called_once_with(mouse.Button.left)

    # 2. UI click with move=True: ensures absolute mode, moves cursor to client_origin + (100, 200), sleeps 0.02s
    mouse_ctrl.reset_mock()
    sleep_mock.reset_mock()
    with (
        patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)),
        patch.object(mi_mod, 'get_moonlight_config', return_value={'Auto Switch Absolute Mouse': True}),
    ):
        interaction.click(100, 200, move=True, down_time=0.2, key='middle')

    assert mouse_ctrl.position == (420, 380)
    assert call(0.02) in sleep_mock.call_args_list
    mouse_ctrl.press.assert_called_once_with(mouse.Button.middle)
    mouse_ctrl.release.assert_called_once_with(mouse.Button.middle)

    # 2b. First click into uncaptured WM_WINDOWED Moonlight engages center clip -> auto-switches & retries click
    mouse_ctrl.reset_mock()
    kb_ctrl.reset_mock()
    interaction._switched_to_absolute = False
    with (
        patch.object(
            mi_mod,
            'get_clip_cursor_rect',
            side_effect=[
                (0, 0, 2560, 1440),        # pre-click: uncaptured
                (1279, 719, 1281, 721),    # post-first-click: captured in relative mode!
                (1279, 719, 1281, 721),    # inside _ensure_absolute_mouse_mode
                (0, 0, 2560, 1440),        # poll after Ctrl+Alt+Shift+M
            ],
        ),
        patch.object(mi_mod, 'get_moonlight_config', return_value={'Auto Switch Absolute Mouse': True}),
    ):
        interaction.click(100, 200, move=True, down_time=0.2, key='left')

    assert interaction._switched_to_absolute is True
    assert call('m') in kb_ctrl.press.call_args_list
    assert mouse_ctrl.press.call_count == 2
    assert mouse_ctrl.release.call_count == 2

    # 3. Verify all button aliases across get_mouse_button / mouse_down / mouse_up
    expected_buttons = {
        'left': mouse.Button.left,
        'right': mouse.Button.right,
        'middle': mouse.Button.middle,
        'x1': mouse.Button.x1,
        'mouse4': mouse.Button.x1,
        'xbutton1': mouse.Button.x1,
        'x2': mouse.Button.x2,
        'mouse5': mouse.Button.x2,
        'xbutton2': mouse.Button.x2,
    }
    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)):
        for alias, expected in expected_buttons.items():
            mouse_ctrl.reset_mock()
            interaction.mouse_down(10, 20, key=alias)
            interaction.mouse_up(key=alias)
            mouse_ctrl.press.assert_called_once_with(expected)
            mouse_ctrl.release.assert_called_once_with(expected)


def test_send_key_coerces_int_keys_and_handles_extra_mouse_buttons(fake_controllers):
    mouse_ctrl, kb_ctrl, _ = fake_controllers
    interaction, _, _ = _make_interaction(foreground=True)

    # Party switch integer keys 1..4 from BaseCombatTask.py:865
    for idx in (1, 2, 3, 4):
        kb_ctrl.reset_mock()
        interaction.send_key(idx, down_time=0.02)
        kb_ctrl.press.assert_called_once_with(str(idx))
        kb_ctrl.release.assert_called_once_with(str(idx))

    kb_ctrl.reset_mock()
    interaction.send_key_down(2)
    interaction.send_key_up(2)
    kb_ctrl.press.assert_called_once_with('2')
    kb_ctrl.release.assert_called_once_with('2')

    # Extra mouse button passed as hotkey ('mouse4' / 'x2')
    mouse_ctrl.reset_mock()
    interaction.send_key('mouse4', down_time=0.01)
    mouse_ctrl.press.assert_called_once_with(mouse.Button.x1)
    mouse_ctrl.release.assert_called_once_with(mouse.Button.x1)


def test_swipe_checks_clickable_interpolates_and_honors_settle_time(fake_controllers):
    mouse_ctrl, _, sleep_mock = fake_controllers

    # Background window -> no-op
    bg_interaction, _, _ = _make_interaction(foreground=False)
    bg_interaction.swipe(100, 200, 300, 400, 200, settle_time=0.15)
    mouse_ctrl.press.assert_not_called()

    # Foreground window -> ensures absolute mode, interpolates steps, sleeps settle_time, releases button
    fg_interaction, _, _ = _make_interaction(foreground=True, x=320, y=180)
    positions = []

    def track_pos(pos):
        positions.append(pos)

    type(mouse_ctrl).position = property(
        lambda self: positions[-1] if positions else (0, 0),
        lambda self, v: track_pos(v),
    )

    with patch.object(mi_mod, 'get_clip_cursor_rect', return_value=(0, 0, 2560, 1440)):
        fg_interaction.swipe(100, 200, 300, 400, 200, settle_time=0.15)

    assert positions[0] == (420, 380)
    assert positions[-1] == (620, 580)
    assert len(positions) >= 10
    assert call(0.15) in sleep_mock.call_args_list
    mouse_ctrl.press.assert_called_once_with(mouse.Button.left)
    mouse_ctrl.release.assert_called_once_with(mouse.Button.left)


def test_input_text_uses_ctrl_alt_shift_v_and_restores_host_clipboard(fake_controllers):
    _, kb_ctrl, sleep_mock = fake_controllers
    interaction, _, _ = _make_interaction(foreground=True)

    written = []
    with (
        patch.object(mi_mod, 'read_clipboard_snapshot', return_value=('text', 'original_clipboard')),
        patch.object(mi_mod, 'write_clipboard_text', side_effect=lambda s: written.append(s) or True),
        patch.object(mi_mod, 'clear_clipboard') as clear_mock,
    ):
        interaction.input_text('无冠者')

    assert written == ['无冠者', 'original_clipboard']
    clear_mock.assert_not_called()
    assert kb_ctrl.press.call_args_list == [
        call(keyboard.Key.ctrl_l),
        call(keyboard.Key.alt_l),
        call(keyboard.Key.shift_l),
        call('v'),
    ]
    assert kb_ctrl.release.call_args_list == [
        call('v'),
        call(keyboard.Key.shift_l),
        call(keyboard.Key.alt_l),
        call(keyboard.Key.ctrl_l),
    ]
    assert call(interaction.PASTE_PRE_COMBO_DELAY) in sleep_mock.call_args_list
    assert call(interaction.PASTE_POST_COMBO_DELAY) in sleep_mock.call_args_list


def test_input_text_clears_clipboard_when_originally_empty_and_skips_when_unfocused(fake_controllers):
    _, kb_ctrl, _ = fake_controllers

    # Originally empty clipboard -> cleared in finally
    interaction, _, _ = _make_interaction(foreground=True)
    with (
        patch.object(mi_mod, 'read_clipboard_snapshot', return_value=('empty', None)),
        patch.object(mi_mod, 'write_clipboard_text', return_value=True) as write_mock,
        patch.object(mi_mod, 'clear_clipboard', return_value=True) as clear_mock,
    ):
        interaction.input_text('Crownless')

    write_mock.assert_called_once_with('Crownless')
    clear_mock.assert_called_once()

    # Unfocused -> does not touch clipboard or keyboard
    kb_ctrl.reset_mock()
    bg_interaction, _, _ = _make_interaction(foreground=False)
    with patch.object(mi_mod, 'write_clipboard_text') as write_bg:
        bg_interaction.input_text('无冠者')
    write_bg.assert_not_called()
    kb_ctrl.press.assert_not_called()


def test_win32_clipboard_helpers_utf16_roundtrip_mocked():
    buf = ctypes.create_string_buffer(256)
    addr = ctypes.addressof(buf)
    fake_user32 = MagicMock()
    fake_kernel32 = MagicMock()

    fake_user32.CreateWindowExW.return_value = 777
    fake_user32.OpenClipboard.return_value = 1
    fake_user32.EmptyClipboard.return_value = 1
    fake_user32.SetClipboardData.return_value = 888
    fake_user32.IsClipboardFormatAvailable.return_value = 1
    fake_user32.GetClipboardData.return_value = 888

    fake_kernel32.GlobalAlloc.return_value = 888
    fake_kernel32.GlobalLock.return_value = addr
    fake_kernel32.GlobalUnlock.return_value = 1

    with (
        patch.object(mi_mod, '_user32', fake_user32),
        patch.object(mi_mod, '_kernel32', fake_kernel32),
    ):
        assert mi_mod.write_clipboard_text('无冠者 🔑 Crownless') is True
        kind, value = mi_mod.read_clipboard_snapshot()
        assert kind == 'text'
        assert value == '无冠者 🔑 Crownless'
