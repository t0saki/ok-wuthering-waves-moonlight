# Agent Instructions

## Python

- When running Python commands in this repository, use the local virtual environment if it exists.
- On Windows/PowerShell, prefer `.\.venv\Scripts\python.exe` when present, and **always** prefix commands with `$env:__COMPAT_LAYER = 'RunAsInvoker'` so Windows AppCompat (`RUNASADMIN`) never triggers interactive UAC elevation prompts or detaches stdout:
  ```powershell
  $env:__COMPAT_LAYER = 'RunAsInvoker'; .\.venv\Scripts\python.exe ...
  ```
- For headless unit test runs on Windows/PowerShell, use `fork/run_tests_safe.py` (which snapshots/restores `configs/*.json` and enforces offscreen Qt + `RunAsInvoker`), or set:
  ```powershell
  $env:__COMPAT_LAYER = 'RunAsInvoker'; $env:PYTHONDONTWRITEBYTECODE = '1'; $env:QT_QPA_PLATFORM = 'offscreen'; $env:OK_DISABLE_FILE_LOG = '1'; .\.venv\Scripts\python.exe -u run_test.py <test_file>
  ```
- On POSIX shells, prefer `./.venv/bin/python` when present.
- Fall back to `python` only when no local `.venv` interpreter exists.
- Prefer invoking the interpreter directly instead of relying on shell activation.
