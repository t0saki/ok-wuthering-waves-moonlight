"""Opt-in combat frame recorder for tuning team rotations (set OKWW_RECORD_FRAMES=1).

Saves the frames the task itself saw during combat as JPEG files named by the time the
frame was received, so they line up with the timestamps in logs/ok-script.log:
    working/rec/<session start>/<HHMMSS_mmm>.jpg
Nothing runs unless the environment variable is set.
"""
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

_lock = threading.Lock()
_started = False
MAX_FRAMES = 6000
KEEP_AFTER_COMBAT = 3.0


def maybe_start_frame_recorder(task):
    """Start the recorder thread once per process when OKWW_RECORD_FRAMES is set."""
    global _started
    if _started or not os.environ.get("OKWW_RECORD_FRAMES"):
        return
    with _lock:
        if _started:
            return
        _started = True
    try:
        interval = float(os.environ.get("OKWW_RECORD_INTERVAL", "0.25"))
    except ValueError:
        interval = 0.25
    # Not under screenshots/: the framework clears that folder in debug mode and above 300 MB.
    folder = Path("working") / "rec" / datetime.now().strftime("%Y%m%d_%H%M%S")
    thread = threading.Thread(target=_record_loop, args=(task, folder, max(interval, 0.05)),
                              name="TeamFrameRecorder", daemon=True)
    thread.start()
    logger.info(f"team_frame_recorder started folder={folder} interval={interval}")


def _record_loop(task, folder, interval):
    import cv2

    saved = 0
    last_frame_time = 0
    last_combat = 0
    while saved < MAX_FRAMES:
        time.sleep(interval)
        try:
            executor = task.executor
            now = time.time()
            if getattr(task, "_in_combat", False):
                last_combat = now
            if now - last_combat > KEEP_AFTER_COMBAT:
                continue
            frame = getattr(executor, "_last_frame", None)
            if frame is None:
                frame = getattr(executor, "_frame", None)
            frame_time = getattr(executor, "_last_frame_time", 0)
            if frame is None or frame_time == last_frame_time:
                continue
            last_frame_time = frame_time
            folder.mkdir(parents=True, exist_ok=True)
            stamp = datetime.fromtimestamp(frame_time).strftime("%H%M%S_%f")[:-3]
            cv2.imwrite(str(folder / f"{stamp}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
            saved += 1
        except Exception as e:  # never let diagnostics disturb the run
            logger.warning(f"team_frame_recorder skipped a frame: {e!r}")
    logger.info(f"team_frame_recorder stopped after {saved} frames")
