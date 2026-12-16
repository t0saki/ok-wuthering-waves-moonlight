"""Run repository unit tests safely without mutating live configs/*.json or popping UAC.

Upstream TaskTestCase suites load game screenshots and invoke load_hotkey(), which
writes detected key labels into configs/Game Hotkey.json (and may create other files
in configs/). This wrapper snapshots top-level files in configs/ before running
run_test.py and restores them afterwards, while enforcing RunAsInvoker, offscreen Qt,
no .pyc writes, and disabled file logging.

Usage (from the repo root):
    .venv/Scripts/python.exe fork/run_tests_safe.py                     # all Test*.py & test_*.py
    .venv/Scripts/python.exe fork/run_tests_safe.py tests/TestChar.py   # specific suite(s)
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent
CONFIGS = ROOT / "configs"
TESTS_DIR = ROOT / "tests"
TEST_FILE_RE = re.compile(r"^(Test|test_).*\.py$")


def discover_test_files(paths: Sequence[str]) -> list[str]:
    if not paths:
        if not TESTS_DIR.is_dir():
            return []
        return sorted(
            p.relative_to(ROOT).as_posix()
            for p in TESTS_DIR.glob("*.py")
            if p.is_file() and TEST_FILE_RE.match(p.name)
        )

    resolved: list[str] = []
    for raw in paths:
        candidate = Path(raw)
        full = candidate if candidate.is_absolute() else (ROOT / candidate)
        if full.is_dir():
            for p in sorted(full.glob("*.py")):
                if p.is_file() and TEST_FILE_RE.match(p.name):
                    try:
                        resolved.append(p.relative_to(ROOT).as_posix())
                    except ValueError:
                        resolved.append(str(p))
        else:
            resolved.append(raw)
    return resolved


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if any(arg in ("-h", "--help") for arg in raw_args):
        print(__doc__)
        return 0

    tests = discover_test_files(raw_args)
    if not tests:
        print("No matching test files found.", file=sys.stderr)
        return 2

    configs_existed = CONFIGS.is_dir()
    backup = Path(tempfile.mkdtemp(prefix="lh_configs_"))
    originals = [p for p in CONFIGS.iterdir() if p.is_file()] if configs_existed else []
    for p in originals:
        shutil.copy2(p, backup / p.name)

    env = dict(
        os.environ,
        __COMPAT_LAYER="RunAsInvoker",
        PYTHONDONTWRITEBYTECODE="1",
        QT_QPA_PLATFORM="offscreen",
        OK_DISABLE_FILE_LOG="1",
    )

    failed: list[str] = []
    try:
        for test in tests:
            result = subprocess.run(
                [sys.executable, "-B", "-u", "run_test.py", test],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            combined = (result.stdout or "") + "\n" + (result.stderr or "")
            tail = [
                line
                for line in combined.splitlines()
                if line.startswith(("Ran ", "OK (", "FAILED", "ERROR:", "FAIL:"))
                or line.strip() == "OK"
            ]
            print(
                f"{test}: {' | '.join(tail) or 'no summary'} (exit {result.returncode})",
                flush=True,
            )
            if result.returncode != 0:
                print(combined.strip(), file=sys.stderr, flush=True)
                failed.append(test)
    finally:
        original_names = {p.name for p in originals}
        if CONFIGS.is_dir():
            for p in originals:
                shutil.copy2(backup / p.name, p)
            for p in list(CONFIGS.iterdir()):
                if p.is_file() and p.name not in original_names:
                    p.unlink(missing_ok=True)
            if not configs_existed and not any(CONFIGS.iterdir()):
                CONFIGS.rmdir()
        shutil.rmtree(backup, ignore_errors=True)

    status_msg = "FAILED: " + ", ".join(failed) if failed else f"all {len(tests)} suite(s) passed"
    print(f"configs restored; {status_msg}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
