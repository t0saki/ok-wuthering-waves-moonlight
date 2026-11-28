import os.path

import cv2

from ok import Config, Logger, get_path_relative_to_exe, og
from src.moonlight_config import is_moonlight_hwnd, is_moonlight_windows_config
from src.moonlight_reconnect import ensure_moonlight_stream_connected, is_sdl_stream_open

logger = Logger.get_logger(__name__)


def scrub_browser_device(device_manager=None, app_config=None):
    """Remove web cloud 'browser' device state so Moonlight never hijacks preferred='browser'."""
    if device_manager is None:
        device_manager = getattr(og, 'device_manager', None)
    if app_config is None:
        app_config = getattr(og, 'config', None)

    if isinstance(app_config, dict) and is_moonlight_windows_config(app_config):
        app_config.pop('browser', None)

    og_cfg = getattr(og, 'config', None)
    if isinstance(og_cfg, dict) and is_moonlight_windows_config(og_cfg):
        og_cfg.pop('browser', None)

    if device_manager is None:
        return

    cfg_to_check = app_config if isinstance(app_config, dict) else og_cfg
    if cfg_to_check is not None and not is_moonlight_windows_config(cfg_to_check):
        return

    device_manager.browser_config = None
    device_dict = getattr(device_manager, 'device_dict', None)
    if isinstance(device_dict, dict):
        device_dict.pop('browser', None)

    dm_config = getattr(device_manager, 'config', None)
    switched_from_browser = False
    if isinstance(dm_config, dict):
        if dm_config.get('preferred') in ('browser', '', None):
            pc_key = 'pc'
            if isinstance(device_dict, dict):
                for key in device_dict:
                    if key == 'pc' or (isinstance(key, str) and key.startswith('pc_')):
                        pc_key = key
                        break
            dm_config['preferred'] = pc_key
            switched_from_browser = True
        if dm_config.get('capture') in ('browser', '', None):
            dm_config['capture'] = 'windows'

    capture_method = getattr(device_manager, 'capture_method', None)
    if capture_method is not None and type(capture_method).__name__ == 'BrowserCaptureMethod':
        try:
            capture_method.close()
        except Exception:
            pass
        device_manager.capture_method = None
        switched_from_browser = True

    if switched_from_browser:
        do_refresh = getattr(device_manager, 'do_refresh', None)
        if callable(do_refresh):
            try:
                do_refresh(True)
            except Exception:
                pass
        do_start = getattr(device_manager, 'do_start', None)
        if callable(do_start):
            try:
                do_start(notify=False)
            except Exception:
                pass


def _wrap_start_controller_check_device_error(target):
    """Wrap check_device_error on a StartController class or instance to auto-reconnect Moonlight."""
    if target is None:
        return
    original = getattr(target, 'check_device_error', None)
    if not callable(original) or getattr(original, '_is_moonlight_guarded', None) is True:
        return

    is_class = isinstance(target, type)

    if is_class:
        def _guarded_check_device_error(self, *args, **kwargs):
            cfg = getattr(self, 'config', None) or getattr(og, 'config', None)
            dm = getattr(og, 'device_manager', None)
            if is_moonlight_windows_config(cfg):
                scrub_browser_device(device_manager=dm, app_config=cfg)
                hwnd_window = getattr(dm, 'hwnd_window', None) if dm is not None else None
                if not is_sdl_stream_open(hwnd_window):
                    if ensure_moonlight_stream_connected(hwnd_window=hwnd_window, timeout=18.0) and dm is not None:
                        for fn_name, fn_args in (('do_refresh', (True,)), ('do_start', (False,))):
                            fn = getattr(dm, fn_name, None)
                            if callable(fn):
                                try:
                                    fn(*fn_args)
                                except Exception:
                                    pass
            return original(self, *args, **kwargs)
    else:
        def _guarded_check_device_error(*args, **kwargs):
            cfg = getattr(target, 'config', None) or getattr(og, 'config', None)
            dm = getattr(og, 'device_manager', None)
            if is_moonlight_windows_config(cfg):
                scrub_browser_device(device_manager=dm, app_config=cfg)
                hwnd_window = getattr(dm, 'hwnd_window', None) if dm is not None else None
                if not is_sdl_stream_open(hwnd_window):
                    if ensure_moonlight_stream_connected(hwnd_window=hwnd_window, timeout=18.0) and dm is not None:
                        for fn_name, fn_args in (('do_refresh', (True,)), ('do_start', (False,))):
                            fn = getattr(dm, fn_name, None)
                            if callable(fn):
                                try:
                                    fn(*fn_args)
                                except Exception:
                                    pass
            return original(*args, **kwargs)

    _guarded_check_device_error._is_moonlight_guarded = True
    target.check_device_error = _guarded_check_device_error


def install_moonlight_safeguards(device_manager=None, executor=None, app_config=None, start_controller=None):
    """Ensure Moonlight never hijacks to browser, auto-reconnects SDL_app, and is never killed on stop."""
    if device_manager is None:
        device_manager = getattr(og, 'device_manager', None)
    if executor is None:
        executor = getattr(og, 'executor', None)
    if app_config is None:
        app_config = getattr(og, 'config', None)

    scrub_browser_device(device_manager=device_manager, app_config=app_config)

    if device_manager is not None:
        original_stop_hwnd = getattr(device_manager, 'stop_hwnd', None)
        if callable(original_stop_hwnd) and getattr(original_stop_hwnd, '_is_moonlight_guarded', None) is not True:
            def _guarded_stop_hwnd():
                hwnd_window = getattr(device_manager, 'hwnd_window', None)
                cfg = app_config if isinstance(app_config, dict) else getattr(og, 'config', None)
                if is_moonlight_hwnd(hwnd_window) or is_moonlight_windows_config(cfg):
                    logger.info('Moonlight safeguard: ignoring stop_hwnd() so Moonlight.exe stays open')
                    return
                return original_stop_hwnd()

            _guarded_stop_hwnd._is_moonlight_guarded = True
            device_manager.stop_hwnd = _guarded_stop_hwnd

    if is_moonlight_windows_config(app_config):
        if start_controller is not None:
            _wrap_start_controller_check_device_error(start_controller)
        try:
            from ok.core.start_controller import StartController
            _wrap_start_controller_check_device_error(StartController)
        except Exception:
            pass
        for owner in (
            og,
            getattr(og, 'app', None),
            getattr(getattr(og, 'ok', None), '_app', None),
            getattr(getattr(og, 'ok', None), '_headless_app', None),
        ):
            ctrl = getattr(owner, 'start_controller', None) if owner is not None else None
            if ctrl is not None:
                _wrap_start_controller_check_device_error(ctrl)

    if executor is not None and is_moonlight_windows_config(app_config):
        get_all_tasks = getattr(executor, 'get_all_tasks', None)
        if callable(get_all_tasks):
            try:
                tasks = list(get_all_tasks())
            except Exception:
                tasks = []
            for task in tasks:
                task.exit_after_task = False
                if isinstance(getattr(task, 'config', None), dict) and task.config.get('Exit After Task'):
                    task.config['Exit After Task'] = False


class Globals:

    def __init__(self, exit_event):
        self._yolo_model = None
        self.mini_map_arrow = None
        self.logged_in = False
        install_moonlight_safeguards()

    @property
    def yolo_model(self):
        if self._yolo_model is None:
            weights = get_path_relative_to_exe(os.path.join("assets", "echo_model", "echo.onnx"))
            if og.config.get("ocr").get("params").get("use_openvino"):
                logger.info("yolo_model Using OpenVinoYolo8Detect")
                from src.OpenVinoYolo8Detect import OpenVinoYolo8Detect
                self._yolo_model = OpenVinoYolo8Detect(
                    weights=weights)
            else:
                logger.info("yolo_model Using OnnxYolo8Detect")
                from src.OnnxYolo8Detect import OnnxYolo8Detect
                self._yolo_model = OnnxYolo8Detect(
                    weights=weights)
        return self._yolo_model

    def yolo_detect(self, image, threshold=0.6, label=-1):
        return self.yolo_model.detect(image, threshold=threshold, label=label)


if __name__ == "__main__":
    glbs = Globals(exit_event=None)
