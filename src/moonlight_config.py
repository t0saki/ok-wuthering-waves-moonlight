import os
from pathlib import Path

from ok import ConfigOption, Icon, og

MOONLIGHT_CONFIG_NAME = 'Moonlight Config'
GAME_LANGUAGE_OPTIONS = ['zh_CN', 'zh_TW', 'en_US']

DEFAULT_MOONLIGHT_CONFIG = {
    'Game Language': 'zh_CN',
    'Auto Switch Absolute Mouse': True,
    'Restore Relative Mouse On Stop': False,
    'Stream Compression Tolerance': True,
}

moonlight_config_option = ConfigOption(
    MOONLIGHT_CONFIG_NAME,
    dict(DEFAULT_MOONLIGHT_CONFIG),
    description='Moonlight streaming settings for remote Wuthering Waves automation',
    config_description={
        'Game Language': 'In-game text language inside the Moonlight stream (Moonlight window titles do not include the game name).',
        'Auto Switch Absolute Mouse': 'Automatically switch Moonlight to Remote Desktop / Absolute Mouse mode (Ctrl+Alt+Shift+M) when cursor is center-clipped.',
        'Restore Relative Mouse On Stop': 'Restore Moonlight Relative Mouse mode when automation stops (only if switched automatically).',
        'Stream Compression Tolerance': 'Enable stream-tolerant combat lock-on, health bar color thresholds, and retarget intervals.',
    },
    config_type={
        'Game Language': {
            'type': 'drop_down',
            'options': list(GAME_LANGUAGE_OPTIONS),
        },
    },
    show_at_tab=True,
    icon=Icon.SYNC,
)


def _extract_raw_moonlight_config(source):
    if source is None:
        return None
    if isinstance(source, dict):
        return source

    direct = getattr(source, 'moonlight_config', None)
    if isinstance(direct, dict):
        return direct

    get_global = getattr(source, 'get_global_config', None)
    if callable(get_global):
        for key in (MOONLIGHT_CONFIG_NAME, moonlight_config_option):
            try:
                cfg = get_global(key)
                if isinstance(cfg, dict):
                    return cfg
            except Exception:
                continue

    global_cfg = getattr(source, 'global_config', None)
    if global_cfg is not None:
        get_cfg = getattr(global_cfg, 'get_config', None)
        if callable(get_cfg):
            for key in (MOONLIGHT_CONFIG_NAME, moonlight_config_option):
                try:
                    cfg = get_cfg(key)
                    if isinstance(cfg, dict):
                        return cfg
                except Exception:
                    continue

    return None


def get_moonlight_config(task_or_app=None) -> dict:
    """Return effective Moonlight settings merged over DEFAULT_MOONLIGHT_CONFIG."""
    raw = _extract_raw_moonlight_config(task_or_app)
    if raw is None:
        raw = _extract_raw_moonlight_config(og)

    merged = dict(DEFAULT_MOONLIGHT_CONFIG)
    if isinstance(raw, dict):
        lang = raw.get('Game Language')
        if isinstance(lang, str) and lang in GAME_LANGUAGE_OPTIONS:
            merged['Game Language'] = lang
        for key in (
            'Auto Switch Absolute Mouse',
            'Restore Relative Mouse On Stop',
            'Stream Compression Tolerance',
        ):
            value = raw.get(key)
            if isinstance(value, bool):
                merged[key] = value
    return merged


def is_moonlight_exe(exe_value) -> bool:
    """Return True if an executable name/path or list of names targets Moonlight."""
    if isinstance(exe_value, (str, Path)):
        text = str(exe_value).strip().strip('"')
        if not text:
            return False
        base = os.path.basename(text).casefold()
        return base == 'moonlight.exe' or base.startswith('moonlight')
    if isinstance(exe_value, (list, tuple, set)):
        return any(is_moonlight_exe(item) for item in exe_value)
    return False


def is_moonlight_windows_config(app_config=None) -> bool:
    """Return True if an ok-script app config's 'windows' section targets Moonlight."""
    if app_config is None:
        app_config = getattr(og, 'config', None)
    if not isinstance(app_config, dict):
        return False
    windows_cfg = app_config.get('windows')
    if not isinstance(windows_cfg, dict):
        return False
    hwnd_class = windows_cfg.get('hwnd_class')
    if isinstance(hwnd_class, str) and hwnd_class == 'SDL_app':
        return True
    if isinstance(hwnd_class, (list, tuple, set)) and 'SDL_app' in hwnd_class:
        return True
    return is_moonlight_exe(windows_cfg.get('exe'))


def is_moonlight_hwnd(hwnd_window) -> bool:
    """Return True if an HwndWindow instance is configured for or bound to Moonlight."""
    if hwnd_window is None:
        return False
    hwnd_class = getattr(hwnd_window, 'hwnd_class', None)
    if isinstance(hwnd_class, str) and hwnd_class == 'SDL_app':
        return True
    if isinstance(hwnd_class, (list, tuple, set)) and 'SDL_app' in hwnd_class:
        return True
    if is_moonlight_exe(getattr(hwnd_window, 'exe_full_path', None)):
        return True
    if is_moonlight_exe(getattr(hwnd_window, 'exe_names', None)):
        return True
    return False


def is_moonlight_target(device_manager=None, hwnd_window=None, interaction=None, app_config=None) -> bool:
    """Return True when the active runtime target is a Moonlight stream window."""
    if interaction is not None and type(interaction).__name__ == 'MoonlightInteraction':
        return True

    if device_manager is not None:
        get_preferred = getattr(device_manager, 'get_preferred_device', None)
        if callable(get_preferred):
            try:
                device = get_preferred()
            except Exception:
                device = None
            if isinstance(device, dict):
                dev_type = device.get('device')
                if dev_type is not None and dev_type != 'windows':
                    return False
                if dev_type == 'windows':
                    if is_moonlight_exe(device.get('full_path')) or is_moonlight_exe(device.get('exe')):
                        return True
                    dm_hwnd = hwnd_window if hwnd_window is not None else getattr(device_manager, 'hwnd_window', None)
                    if is_moonlight_hwnd(dm_hwnd):
                        return True
                    if is_moonlight_windows_config(app_config):
                        return True

    if is_moonlight_hwnd(hwnd_window):
        return True

    return False
