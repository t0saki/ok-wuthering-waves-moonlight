from __future__ import annotations

import codecs
import json
import logging
import os
import shutil
import struct
from pathlib import Path

logger = logging.getLogger(__name__)

# Runtime, device-binding, cache, and transient Qt UI state files that should
# never be migrated from a native ok-ww installation into Moonlight mode.
EXCLUDED_CONFIG_FILES: frozenset[str] = frozenset({
    "devices.json",
    "child_session.json",
    "schedule_tasks_cache.json",
    "main_window.json",
    "log_window.json",
    "tasks_page.json",
    "template_tab.json",
})

_KNOWN_OKWW_CONFIG_MARKERS: frozenset[str] = frozenset({
    "basic options.json",
    "dailytask.json",
    "game hotkey.json",
    "game hotkey config.json",
    "autocombattask.json",
    "autopicktask.json",
    "famechotask.json",
    "farmechotask.json",
    "character config.json",
    "monthly card config.json",
})


def _is_eligible_config_name(filename: str) -> bool:
    if not filename or filename.startswith("_"):
        return False
    lowered = filename.casefold()
    if not lowered.endswith(".json"):
        return False
    if lowered in EXCLUDED_CONFIG_FILES:
        return False
    return True


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return Path(os.path.abspath(str(path)))


def _expand_install_root_to_configs(candidate: Path) -> list[Path]:
    """Expand an ok-ww install root, binary path, or configs dir into candidate config dirs."""
    try:
        p = Path(os.path.expandvars(str(candidate).strip().strip('"')))
    except Exception:
        return []

    if not str(p):
        return []

    # Strip trailing arguments if a registry value like '"D:\Games\ok-ww\ok-ww.exe" --arg' was passed
    raw = str(p)
    exe_idx = raw.casefold().find(".exe")
    if exe_idx >= 0:
        p = Path(raw[: exe_idx + 4])

    base = p.parent if p.suffix.casefold() == ".exe" else p

    expanded: list[Path] = []
    seen: set[str] = set()

    def _add(cand: Path) -> None:
        key = str(cand).casefold()
        if key not in seen:
            seen.add(key)
            expanded.append(cand)

    # Check standard sub-layouts under base first, then base itself (when caller passed configs/ directly)
    for rel in (
        Path("data") / "apps" / "ok-ww" / "working" / "configs",
        Path("working") / "configs",
        Path("configs"),
        Path("."),
    ):
        _add(base / rel if rel != Path(".") else base)

    # If base is nested inside an ok-ww directory (e.g. .../ok-ww/python/pythonw.exe), check its configs/ subdirs
    for parent in base.parents:
        if parent.name.casefold() == "ok-ww":
            for rel in (
                Path("data") / "apps" / "ok-ww" / "working" / "configs",
                Path("working") / "configs",
                Path("configs"),
            ):
                _add(parent / rel)

    return expanded


def _looks_like_okww_configs_dir(cfg_dir: Path, excluded_resolved: set[Path]) -> bool:
    try:
        if not cfg_dir.is_dir():
            return False
        resolved = _safe_resolve(cfg_dir)
        if resolved in excluded_resolved:
            return False
        for parent in resolved.parents:
            if "moonlight" in parent.name.casefold():
                return False
        entries = list(cfg_dir.iterdir())
    except OSError:
        return False

    has_eligible = False
    for entry in entries:
        try:
            if not entry.is_file():
                continue
        except OSError:
            continue
        name_low = entry.name.casefold()
        if name_low in _KNOWN_OKWW_CONFIG_MARKERS:
            return True
        if _is_eligible_config_name(entry.name):
            has_eligible = True
    return has_eligible and cfg_dir.name.casefold() == "configs"


def _iter_uninstall_registry_roots() -> list[Path]:
    try:
        import winreg
    except ImportError:
        return []

    uninstall_key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    views = (
        getattr(winreg, "KEY_WOW64_64KEY", 0),
        getattr(winreg, "KEY_WOW64_32KEY", 0),
    )
    results: list[Path] = []

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in views:
            try:
                with winreg.OpenKey(hive, uninstall_key, 0, winreg.KEY_READ | view) as key:
                    subkey_count = winreg.QueryInfoKey(key)[0]
                    for idx in range(subkey_count):
                        try:
                            sub_name = winreg.EnumKey(key, idx)
                            with winreg.OpenKey(key, sub_name) as subkey:
                                display_name = ""
                                try:
                                    display_name = str(winreg.QueryValueEx(subkey, "DisplayName")[0])
                                except OSError:
                                    pass
                                combined = f"{sub_name} {display_name}".casefold()
                                if "moonlight" in combined:
                                    continue
                                if sub_name.casefold() != "ok-ww" and display_name.casefold() != "ok-ww":
                                    if "ok-ww" not in combined and "ok-wuthering-waves" not in combined:
                                        continue
                                for val_name in (
                                    "InstallLocation",
                                    "InstallPath",
                                    "DisplayIcon",
                                    "UninstallString",
                                ):
                                    try:
                                        raw_val = str(winreg.QueryValueEx(subkey, val_name)[0]).strip()
                                    except OSError:
                                        continue
                                    if raw_val:
                                        results.append(Path(raw_val))
                        except OSError:
                            continue
            except OSError:
                continue
    return results


def _iter_userassist_roots() -> list[Path]:
    try:
        import winreg
    except ImportError:
        return []

    ua_key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
    scored: list[tuple[int, str]] = []

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ua_key) as root:
            guid_count = winreg.QueryInfoKey(root)[0]
            for idx in range(guid_count):
                try:
                    guid = winreg.EnumKey(root, idx)
                    with winreg.OpenKey(root, rf"{guid}\Count") as count_key:
                        val_count = winreg.QueryInfoKey(count_key)[1]
                        for v_idx in range(val_count):
                            try:
                                encoded_name, data, _ = winreg.EnumValue(count_key, v_idx)
                                decoded = os.path.expandvars(codecs.decode(encoded_name, "rot_13"))
                                low = decoded.casefold()
                                if "moonlight" in low or ".lnk" in low or "setup" in low:
                                    continue
                                if r"\ok-ww" not in low and "ok-wuthering" not in low:
                                    continue
                                last_run = (
                                    struct.unpack_from("<Q", data, 60)[0]
                                    if isinstance(data, (bytes, bytearray)) and len(data) >= 68
                                    else 0
                                )
                                scored.append((last_run, decoded))
                            except Exception:
                                continue
                except OSError:
                    continue
    except OSError:
        return []

    scored.sort(key=lambda item: item[0], reverse=True)
    return [Path(path_str) for _, path_str in scored]


def _iter_common_filesystem_roots() -> list[Path]:
    roots: list[Path] = []
    for env_var in ("LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        val = os.environ.get(env_var)
        if val:
            base = Path(val)
            roots.append(base / "ok-ww")
            roots.append(base / "Programs" / "ok-ww")

    for drive in "CDEFG":
        drive_root = Path(f"{drive}:\\")
        try:
            if not drive_root.exists():
                continue
        except OSError:
            continue
        roots.append(drive_root / "Games" / "ok-ww")
        roots.append(drive_root / "ok-ww")
    return roots


def find_host_okww_config_dir(exclude_dir: str | Path | None = None) -> Path | None:
    """Locate an existing native host ok-ww `configs/` directory, or return None."""
    try:
        excluded_resolved: set[Path] = set()
        if exclude_dir is not None:
            excluded_resolved.add(_safe_resolve(Path(exclude_dir)))
        repo_configs = _safe_resolve(Path(__file__).resolve().parents[1] / "configs")
        excluded_resolved.add(repo_configs)

        env_override = os.environ.get("OK_WW_LEGACY_CONFIG_DIR", "").strip()
        if env_override:
            for cfg in _expand_install_root_to_configs(Path(env_override)):
                if _looks_like_okww_configs_dir(cfg, excluded_resolved):
                    return cfg

        candidate_roots: list[Path] = []
        candidate_roots.extend(_iter_uninstall_registry_roots())
        candidate_roots.extend(_iter_userassist_roots())
        candidate_roots.extend(_iter_common_filesystem_roots())

        seen_dirs: set[str] = set()
        for root in candidate_roots:
            for cfg_dir in _expand_install_root_to_configs(root):
                norm = str(cfg_dir).casefold()
                if norm in seen_dirs:
                    continue
                seen_dirs.add(norm)
                if _looks_like_okww_configs_dir(cfg_dir, excluded_resolved):
                    return cfg_dir
    except Exception:
        logger.debug("Unexpected error while searching for host ok-ww configs", exc_info=True)
    return None


def migrate_host_okww_configs(
    target_config_dir: str | Path = "configs",
    source_dir: str | Path | None = None,
) -> list[str]:
    """
    Copy user `*.json` config files from an existing host `ok-ww` installation
    into `target_config_dir` without overwriting existing files (`overwrite=False`),
    skipping `devices.json` and transient runtime/UI state files.

    Never raises; returns the sorted list of copied JSON filenames.
    """
    copied: list[str] = []
    try:
        target_path = Path(target_config_dir)
        target_resolved = _safe_resolve(target_path)

        if source_dir is not None:
            src_candidates = _expand_install_root_to_configs(Path(source_dir))
            src_path: Path | None = None
            for cand in src_candidates:
                try:
                    if cand.is_dir():
                        src_path = cand
                        break
                except OSError:
                    continue
        else:
            src_path = find_host_okww_config_dir(exclude_dir=target_path)

        if src_path is None or not src_path.is_dir():
            return []

        if _safe_resolve(src_path) == target_resolved:
            return []

        entries = sorted(src_path.iterdir(), key=lambda p: p.name.casefold())
        dir_ensured = False

        for entry in entries:
            try:
                if not entry.is_file():
                    continue
                if not _is_eligible_config_name(entry.name):
                    continue

                dest_file = target_path / entry.name
                if dest_file.exists():
                    continue

                raw_text = entry.read_text(encoding="utf-8")
                parsed = json.loads(raw_text)
                if not isinstance(parsed, dict):
                    continue

                if not dir_ensured:
                    target_path.mkdir(parents=True, exist_ok=True)
                    dir_ensured = True

                shutil.copy2(entry, dest_file)
                copied.append(entry.name)
            except Exception:
                logger.debug("Skipping config file during migration: %s", entry, exc_info=True)
                continue

        if copied:
            logger.info(
                "Migrated %d config file(s) from %s to %s",
                len(copied),
                src_path,
                target_path,
            )
    except Exception:
        logger.debug("Config migration failed safely", exc_info=True)
        return copied

    return sorted(copied)
