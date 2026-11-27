from __future__ import annotations

import codecs
import json
import os
import struct
from pathlib import Path
from unittest import mock

import pytest

from src import config_migration
from src.config_migration import (
    EXCLUDED_CONFIG_FILES,
    find_host_okww_config_dir,
    migrate_host_okww_configs,
)


def _write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_migrate_copies_only_eligible_json_files_without_overwriting(tmp_path: Path) -> None:
    source = tmp_path / "legacy_okww" / "configs"
    target = tmp_path / "moonlight" / "configs"

    # Valid user task & global configs (including CJK keys/values)
    _write_json(source / "DailyTask.json", {"Which to Farm": "Tacet Suppression", "Exit After Task": True})
    _write_json(source / "Basic Options.json", {"Start/Stop": "F9", "Trigger Interval": 1})
    _write_json(source / "ChangeEchoTask.json", {"目标属性": "攻击"})
    _write_json(source / "Game Hotkey.json", {"Echo Key": "q", "Liberation Key": "r"})

    # Excluded runtime / device / UI state files
    for excluded_name in EXCLUDED_CONFIG_FILES:
        _write_json(source / excluded_name, {"runtime": True})
    _write_json(source / "_ok.json", {"window_x": 100})
    _write_json(source / "_con_full_size.json", {"0": 439})

    # Non-JSON, backup, corrupt JSON, non-dict JSON, and subdirectories
    (source / "_ok.json.backup-20261023").write_text('{"window_x": 1}', encoding="utf-8")
    (source / "notes.txt").write_text("hello", encoding="utf-8")
    (source / "CorruptTask.json").write_text("{not valid json", encoding="utf-8")
    _write_json(source / "ListPayload.json", [1, 2, 3])
    (source / "custom_teams" / "TeamA").mkdir(parents=True)
    _write_json(source / "custom_teams" / "TeamA" / "team.json", {"name": "A"})

    # Pre-existing target file that must NOT be overwritten
    _write_json(target / "DailyTask.json", {"Which to Farm": "Custom Moonlight Setting"})

    copied = migrate_host_okww_configs(target_config_dir=target, source_dir=source)

    assert copied == [
        "Basic Options.json",
        "ChangeEchoTask.json",
        "Game Hotkey.json",
    ]

    # Existing file preserved intact
    assert json.loads((target / "DailyTask.json").read_text(encoding="utf-8")) == {
        "Which to Farm": "Custom Moonlight Setting"
    }
    # CJK content preserved intact
    assert json.loads((target / "ChangeEchoTask.json").read_text(encoding="utf-8")) == {
        "目标属性": "攻击"
    }

    # Excluded files & directories never copied
    assert not (target / "devices.json").exists()
    assert not (target / "child_session.json").exists()
    assert not (target / "_ok.json").exists()
    assert not (target / "CorruptTask.json").exists()
    assert not (target / "ListPayload.json").exists()
    assert not (target / "custom_teams").exists()

    # Second run is strictly idempotent
    assert migrate_host_okww_configs(target_config_dir=target, source_dir=source) == []


def test_migrate_expands_pyappify_install_root_passed_as_source_dir(tmp_path: Path) -> None:
    install_root = tmp_path / "D_Games_ok_ww"
    pyappify_configs = install_root / "data" / "apps" / "ok-ww" / "working" / "configs"
    _write_json(pyappify_configs / "AutoCombatTask.json", {"_enabled": True})
    _write_json(pyappify_configs / "devices.json", {"preferred": "pc_123"})

    target = tmp_path / "target_configs"
    copied = migrate_host_okww_configs(target_config_dir=target, source_dir=install_root)

    assert copied == ["AutoCombatTask.json"]
    assert (target / "AutoCombatTask.json").is_file()
    assert not (target / "devices.json").exists()


def test_migrate_same_source_and_target_is_noop(tmp_path: Path) -> None:
    cfg = tmp_path / "configs"
    _write_json(cfg / "AutoPickTask.json", {"_enabled": True})

    assert migrate_host_okww_configs(target_config_dir=cfg, source_dir=cfg) == []


def test_migrate_handles_missing_source_and_permission_errors_without_raising(tmp_path: Path) -> None:
    target = tmp_path / "out_configs"
    assert migrate_host_okww_configs(target_config_dir=target, source_dir=tmp_path / "does_not_exist") == []
    assert not target.exists()

    source = tmp_path / "src_configs"
    _write_json(source / "GoodTask.json", {"ok": True})
    _write_json(source / "LockedTask.json", {"locked": True})

    orig_read_text = Path.read_text

    def flaky_read_text(self: Path, *args, **kwargs) -> str:
        if self.name == "LockedTask.json":
            raise PermissionError("Access is denied")
        return orig_read_text(self, *args, **kwargs)

    with mock.patch.object(Path, "read_text", autospec=True, side_effect=flaky_read_text):
        copied = migrate_host_okww_configs(target_config_dir=target, source_dir=source)

    assert copied == ["GoodTask.json"]
    assert (target / "GoodTask.json").is_file()
    assert not (target / "LockedTask.json").exists()


def test_find_host_okww_config_dir_env_override_and_self_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    legacy_root = tmp_path / "ok-ww"
    legacy_cfg = legacy_root / "data" / "apps" / "ok-ww" / "working" / "configs"
    _write_json(legacy_cfg / "Basic Options.json", {"Start/Stop": "F9"})

    monkeypatch.setenv("OK_WW_LEGACY_CONFIG_DIR", str(legacy_root))
    found = find_host_okww_config_dir(exclude_dir=tmp_path / "other_configs")
    assert found is not None
    assert found.resolve() == legacy_cfg.resolve()

    # Self-exclusion prevents picking exclude_dir itself
    monkeypatch.setenv("OK_WW_LEGACY_CONFIG_DIR", str(legacy_cfg))
    with (
        mock.patch.object(config_migration, "_iter_uninstall_registry_roots", return_value=[]),
        mock.patch.object(config_migration, "_iter_userassist_roots", return_value=[]),
        mock.patch.object(config_migration, "_iter_common_filesystem_roots", return_value=[]),
    ):
        assert find_host_okww_config_dir(exclude_dir=legacy_cfg) is None


def test_find_host_okww_config_dir_prefers_uninstall_then_newer_userassist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OK_WW_LEGACY_CONFIG_DIR", raising=False)

    old_install = tmp_path / "ok-ww-old"
    old_cfg = old_install / "data" / "apps" / "ok-ww" / "working" / "configs"
    _write_json(old_cfg / "DailyTask.json", {"old": True})

    active_install = tmp_path / "ok-ww"
    active_cfg = active_install / "data" / "apps" / "ok-ww" / "working" / "configs"
    _write_json(active_cfg / "DailyTask.json", {"active": True})

    moonlight_repo = tmp_path / "ok-wuthering-waves-moonlight" / "configs"
    _write_json(moonlight_repo / "DailyTask.json", {"moonlight": True})

    with (
        mock.patch.object(
            config_migration,
            "_iter_uninstall_registry_roots",
            return_value=[moonlight_repo, active_install],
        ),
        mock.patch.object(config_migration, "_iter_userassist_roots", return_value=[old_install]),
        mock.patch.object(config_migration, "_iter_common_filesystem_roots", return_value=[]),
    ):
        found = find_host_okww_config_dir(exclude_dir=tmp_path / "target")
        assert found is not None
        assert found.resolve() == active_cfg.resolve()


def test_userassist_rot13_decoder_sorts_by_last_run(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("winreg")
    import winreg

    older_path = r"D:\Games\ok-ww-old\data\apps\ok-ww\python\pythonw.exe"
    newer_path = r"D:\Games\ok-ww\data\apps\ok-ww\python\pythonw.exe"
    moonlight_path = r"C:\Program Files\Moonlight Game Streaming\Moonlight.exe"

    def make_ua_blob(ts: int) -> bytes:
        buf = bytearray(72)
        struct.pack_into("<Q", buf, 60, ts)
        return bytes(buf)

    fake_values = [
        (codecs.encode(older_path, "rot_13"), make_ua_blob(100), winreg.REG_BINARY),
        (codecs.encode(moonlight_path, "rot_13"), make_ua_blob(999), winreg.REG_BINARY),
        (codecs.encode(newer_path, "rot_13"), make_ua_blob(500), winreg.REG_BINARY),
    ]

    class FakeKey:
        def __init__(self, kind: str) -> None:
            self.kind = kind

        def __enter__(self) -> FakeKey:
            return self

        def __exit__(self, *args: object) -> None:
            pass

    def fake_open_key(root: object, subkey: str, *args: object) -> FakeKey:
        return FakeKey("count" if subkey.endswith("Count") else "root")

    def fake_query_info_key(key: FakeKey) -> tuple[int, int, int]:
        return (1, 0, 0) if key.kind == "root" else (0, len(fake_values), 0)

    monkeypatch.setattr(winreg, "OpenKey", fake_open_key)
    monkeypatch.setattr(winreg, "QueryInfoKey", fake_query_info_key)
    monkeypatch.setattr(winreg, "EnumKey", lambda key, idx: "{GUID-1}")
    monkeypatch.setattr(winreg, "EnumValue", lambda key, idx: fake_values[idx])

    roots = config_migration._iter_userassist_roots()
    assert roots == [Path(newer_path), Path(older_path)]
