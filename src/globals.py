import os.path

import cv2

from ok import Config, Logger, get_path_relative_to_exe, og
from src.moonlight_config import is_moonlight_hwnd, is_moonlight_windows_config

logger = Logger.get_logger(__name__)


def install_moonlight_safeguards(device_manager=None, executor=None, app_config=None):
    """Ensure Moonlight.exe is never terminated by stop_hwnd or Exit After Task."""
    if device_manager is None:
        device_manager = getattr(og, 'device_manager', None)
    if executor is None:
        executor = getattr(og, 'executor', None)
    if app_config is None:
        app_config = getattr(og, 'config', None)

    if device_manager is not None and not getattr(device_manager, '_moonlight_stop_hwnd_guarded', False):
        original_stop_hwnd = getattr(device_manager, 'stop_hwnd', None)
        if callable(original_stop_hwnd):
            def _guarded_stop_hwnd():
                hwnd_window = getattr(device_manager, 'hwnd_window', None)
                cfg = app_config if isinstance(app_config, dict) else getattr(og, 'config', None)
                if is_moonlight_hwnd(hwnd_window) or is_moonlight_windows_config(cfg):
                    logger.info('Moonlight safeguard: ignoring stop_hwnd() so Moonlight.exe stays open')
                    return
                return original_stop_hwnd()

            device_manager.stop_hwnd = _guarded_stop_hwnd
            device_manager._moonlight_stop_hwnd_guarded = True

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
