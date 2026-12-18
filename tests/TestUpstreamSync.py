from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

import polib
from pyappify import versions as pyappify_versions

ROOT = Path(__file__).resolve().parent.parent


def _load_script_module(name: str, rel_path: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sync_ci = _load_script_module("sync_upstream_ci", ".github/scripts/sync_upstream_ci.py")
invariants_mod = _load_script_module("verify_fork_invariants", ".github/scripts/verify_fork_invariants.py")
release_notes_mod = _load_script_module("generate_release_notes", ".github/scripts/generate_release_notes.py")
prep_pkg_mod = _load_script_module("prepare_packaging_tree", ".github/scripts/prepare_packaging_tree.py")
safe_runner_mod = _load_script_module("run_tests_safe", "fork/run_tests_safe.py")


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed ({res.returncode}): {res.stderr}")
    return res


def _init_git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "master")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test User")
    _git(path, "config", "core.autocrlf", "false")
    _git(path, "config", "merge.ours.driver", "true")


def _build_po_text(entries: list[tuple[str, str]], revision_date: str = "2026-12-01 00:00+0000") -> str:
    po = polib.POFile()
    po.metadata = {
        "Project-Id-Version": "lunar-helper",
        "PO-Revision-Date": revision_date,
        "MIME-Version": "1.0",
        "Content-Type": "text/plain; charset=UTF-8",
        "Content-Transfer-Encoding": "8bit",
    }
    for msgid, msgstr in entries:
        po.append(polib.POEntry(msgid=msgid, msgstr=msgstr))
    return str(po)


def _populate_valid_fork_tree(repo: Path) -> None:
    (repo / "src" / "char").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "task").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "gui").mkdir(parents=True, exist_ok=True)

    (repo / "src" / "char" / "CustomCharLoader.py").write_text(
        "def build_team_char(task, char, cls): return char\n"
        "def is_guarded_team_char(x): return False\n"
        "def normalize_team(x): return tuple(x)\n"
        "def resolve_team_char_class(cls, team): return cls\n",
        encoding="utf-8",
    )
    (repo / "src" / "char" / "CharFactory.py").write_text(
        "from src.char.CustomCharLoader import (\n"
        "    build_team_char, is_guarded_team_char, normalize_team, resolve_team_char_class,\n"
        ")\n\n"
        "def apply_team_char_classes(task, chars):\n"
        "    return chars\n",
        encoding="utf-8",
    )
    (repo / "src" / "task" / "BaseCombatTask.py").write_text(
        "from src.char.CharFactory import apply_team_char_classes\n\n"
        "class BaseCombatTask:\n"
        "    def load_chars(self):\n"
        "        apply_team_char_classes(self, [])\n",
        encoding="utf-8",
    )
    (repo / "src" / "gui" / "CharacterCodeTab.py").write_text(
        "class CharacterCodeTab:\n    pass\n",
        encoding="utf-8",
    )
    (repo / "src" / "disguise.py").write_text(
        "def apply_config_disguise(cfg): return cfg\n"
        "def apply_runtime_disguise(cfg): return cfg\n"
        "def apply_window_disguise(win): return win\n",
        encoding="utf-8",
    )
    (repo / "config.py").write_text(
        'version = "dev"\n'
        "config = {\n"
        '    "custom_tabs": [["src.gui.CharacterCodeTab", "CharacterCodeTab"]],\n'
        "}\n"
        "from src.disguise import apply_config_disguise\n"
        "apply_config_disguise(config)\n",
        encoding="utf-8",
    )
    (repo / "main.py").write_text(
        "from config import config\n"
        "from src.disguise import apply_runtime_disguise\n"
        "apply_runtime_disguise(config)\n",
        encoding="utf-8",
    )
    (repo / "src" / "globals.py").write_text(
        "from src.disguise import apply_window_disguise\n\n"
        "class Globals:\n"
        "    def on_show_main_window(self, main_window):\n"
        "        apply_window_disguise(main_window)\n",
        encoding="utf-8",
    )
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "lunar-helper"\nversion = "0.0.1"\n',
        encoding="utf-8",
    )
    (repo / "pyappify.yml").write_text(
        'name: "lunar-helper"\n'
        "uac: true\n"
        'icon: "icons/icon.png"\n'
        'website: "https://github.com/t0saki/ok-wuthering-waves-moonlight"\n'
        "profiles:\n"
        '  - name: "China"\n'
        '    git_url: "https://github.com/t0saki/ok-wuthering-waves-moonlight.git"\n'
        "    update:\n"
        "      sources:\n"
        "        - type: github\n"
        '          repo: "t0saki/ok-wuthering-waves-moonlight"\n'
        '  - name: "Global"\n'
        '    git_url: "https://github.com/t0saki/ok-wuthering-waves-moonlight.git"\n'
        "    update:\n"
        "      sources:\n"
        "        - type: github\n"
        '          repo: "t0saki/ok-wuthering-waves-moonlight"\n',
        encoding="utf-8",
    )
    (repo / "deploy.txt").write_text(
        "src\nok\nconfig.py\nmain.py\nlunar-helper.exe\nconfigs/custom_teams\n",
        encoding="utf-8",
    )


class TestUpstreamSync(unittest.TestCase):
    def test_select_target_upstream_tag_filters_fork_and_prerelease_tags(self):
        tags = [
            "v3.8.21",
            "v3.8.23",
            "v3.8.23.1",
            "v3.8.99.1",  # 4-part fork tag must never be treated as an upstream tag
            "v3.8.31",
            "v3.8.32-beta.1",
        ]
        self.assertEqual(sync_ci.select_target_upstream_tag(tags, include_prerelease=False), "v3.8.31")
        self.assertEqual(sync_ci.select_target_upstream_tag(tags, include_prerelease=True), "v3.8.32-beta.1")

    def test_compute_next_fork_tag_and_pyappify_versions_compatibility(self):
        t1 = sync_ci.compute_next_fork_tag("v3.8.31", ["v3.8.23", "v3.8.23.1", "v3.8.31"])
        self.assertEqual(t1, "v3.8.31.1")

        t2 = sync_ci.compute_next_fork_tag("v3.8.31", ["v3.8.31", "v3.8.31.1", "v3.8.31.2"])
        self.assertEqual(t2, "v3.8.31.3")

        t_next_minor = sync_ci.compute_next_fork_tag("v3.8.32", ["v3.8.31.3", "v3.8.32"])
        self.assertEqual(t_next_minor, "v3.8.32.1")

        t_pre = sync_ci.compute_next_fork_tag("v3.8.32-beta.1", ["v3.8.31.1"])
        self.assertEqual(t_pre, "v3.8.32.1-beta.1")
        self.assertFalse(pyappify_versions.is_release_version(t_pre))

        # Verify against installed pyappify.versions
        for tag in (t1, t2, t_next_minor):
            self.assertTrue(pyappify_versions.is_version_tag(tag))
            self.assertTrue(pyappify_versions.is_release_version(tag))

        self.assertTrue(pyappify_versions.is_greater_version("v3.8.31.1", "v3.8.31"))
        self.assertTrue(pyappify_versions.is_greater_version("v3.8.31.2", "v3.8.31.1"))
        self.assertTrue(pyappify_versions.is_greater_version("v3.8.32.1", "v3.8.31.9"))

        ordered = pyappify_versions.sort_version_tags(
            ["v3.8.31", "v3.8.32.1", "v3.8.31.2", "v3.8.31.1", "v3.8.32"]
        )
        self.assertEqual(
            ordered,
            ["v3.8.32.1", "v3.8.32", "v3.8.31.2", "v3.8.31.1", "v3.8.31"],
        )

        self.assertFalse(sync_ci.has_fork_release_tag("v3.8.34", ["v3.8.31.1", "v3.8.31", "v3.8.34"]))
        self.assertFalse(sync_ci.has_fork_release_tag("v3.8.34", ["v3.8.34.1-beta.1", "v3.8.34"]))
        self.assertTrue(sync_ci.has_fork_release_tag("v3.8.34", ["v3.8.34.1", "v3.8.34"]))
        self.assertTrue(sync_ci.has_fork_release_tag("v3.8.34-beta.1", ["v3.8.34.1-beta.1"]))
        self.assertFalse(sync_ci.has_fork_release_tag("v3.8.34-beta.2", ["v3.8.34.1-beta.1"]))
        self.assertTrue(sync_ci.has_fork_release_tag("v3.8.34-beta.2", ["v3.8.34.1"]))

    def test_clone_changelog_section_and_release_notes_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "CHANGELOG.md").write_text(
                "# Changelog\n\n"
                "Release history starts at v3.0.0.\n\n"
                "## v3.8.31 (2026-12-16)\n"
                "- Updated ok-script to 3.0.30.\n"
                "- Improved combat loop.\n\n"
                "## v3.8.30 (2026-12-14)\n"
                "- Older change.\n",
                encoding="utf-8",
            )
            (repo / "CHANGELOG.zh-CN.md").write_text(
                "# Changelog\n\n"
                "版本历史从v3.0.0开始。\n\n"
                "## v3.8.31 (2026-12-16)\n"
                "- 更新 ok-script 至 3.0.30。\n",
                encoding="utf-8",
            )

            modified = sync_ci.clone_changelogs_in_repo(repo, "v3.8.31", "v3.8.31.1")
            self.assertEqual(modified, ["CHANGELOG.md", "CHANGELOG.zh-CN.md"])

            # Idempotent second run
            self.assertEqual(sync_ci.clone_changelogs_in_repo(repo, "v3.8.31", "v3.8.31.1"), [])

            notes = release_notes_mod.build_release_notes(
                tag="v3.8.31.1",
                en_changelog=repo / "CHANGELOG.md",
                zh_changelog=repo / "CHANGELOG.zh-CN.md",
            )
            self.assertIn("Updated ok-script to 3.0.30.", notes)
            self.assertIn("更新 ok-script 至 3.0.30。", notes)

            # Simulate upstream releasing v3.8.32..v3.8.34 while fork had prepended v3.8.31.1
            base_chg = (
                "# Changelog\n\nRelease history starts at v3.0.0.\n\n"
                "## v3.8.31 (2026-12-16)\n- Updated ok-script to 3.0.30.\n\n"
                "## v3.8.30 (2026-12-14)\n- Older change.\n"
            )
            ours_chg = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
            theirs_chg = (
                "# Changelog\n\nRelease history starts at v3.0.0.\n\n"
                "## v3.8.34 (2026-12-18)\n- Fix revive and cloud opt-out.\n\n"
                "## v3.8.32 (2026-12-18)\n- Fix zh-TW login prompt.\n\n"
                "## v3.8.31 (2026-12-16)\n- Updated ok-script to 3.0.30.\n\n"
                "## v3.8.30 (2026-12-14)\n- Older change.\n"
            )
            merged_chg = sync_ci.merge_changelog_text(ours_chg, theirs_chg, base_text=base_chg)
            headings = [line for line in merged_chg.splitlines() if line.startswith("## ")]
            self.assertEqual(
                headings,
                [
                    "## v3.8.34 (2026-12-18)",
                    "## v3.8.32 (2026-12-18)",
                    "## v3.8.31.1 (2026-12-16)",
                    "## v3.8.31 (2026-12-16)",
                    "## v3.8.30 (2026-12-14)",
                ],
            )

    def test_polib_po_merge_and_deterministic_mo_compile(self):
        base_po = _build_po_text([("Daily Task", "日常任务"), ("Old String", "旧文本")])
        ours_po = _build_po_text(
            [
                ("Daily Task", "日常任务"),
                ("Old String", "旧文本"),
                ("Character Code", "角色代码"),  # Fork-added custom tab entry
            ]
        )
        theirs_po = _build_po_text(
            [
                ("Daily Task", "每日一条龙"),  # Upstream updated translation
                ("New Upstream Feature", "新上游功能"),  # Upstream added string
            ],
            revision_date="2026-12-16 12:00+0000",
        )

        merged = sync_ci.merge_po_catalogs(ours_po, theirs_po, base_po_text=base_po)
        by_id = {entry.msgid: entry.msgstr for entry in merged}

        self.assertEqual(by_id["Daily Task"], "每日一条龙")
        self.assertEqual(by_id["New Upstream Feature"], "新上游功能")
        self.assertEqual(by_id["Character Code"], "角色代码")
        self.assertNotIn("Old String", by_id)

        mo_bytes_1 = sync_ci.compile_po_to_mo_bytes(merged)
        mo_bytes_2 = sync_ci.compile_po_to_mo_bytes(str(merged))
        self.assertEqual(mo_bytes_1, mo_bytes_2)

        with tempfile.TemporaryDirectory() as tmp:
            mo_file = Path(tmp) / "ok.mo"
            mo_file.write_bytes(mo_bytes_1)
            parsed_mo = polib.mofile(str(mo_file))
            mo_dict = {e.msgid: e.msgstr for e in parsed_mo}
            self.assertEqual(mo_dict["Character Code"], "角色代码")
            self.assertEqual(mo_dict["New Upstream Feature"], "新上游功能")

    def test_git_discover_and_auto_resolve_merge_in_temp_repos(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp)
            upstream_dir = base_dir / "upstream"
            fork_dir = base_dir / "fork"

            _init_git_repo(upstream_dir)
            (upstream_dir / "pyappify.yml").write_text('name: "ok-ww"\n', encoding="utf-8")
            (upstream_dir / "deploy.txt").write_text("src\nok-ww.exe\n", encoding="utf-8")
            (upstream_dir / "pyproject.toml").write_text(
                '[project]\nname = "ok-ww"\ndependencies = [\n    "ok-script[ocr,qt]==3.0.23",\n]\n',
                encoding="utf-8",
            )
            (upstream_dir / "setup.py").write_text(
                'import setuptools\nsetuptools.setup(name="ok-ww", url="https://github.com/ok-oldking/ok-script")\n',
                encoding="utf-8",
            )
            (upstream_dir / "requirements.txt").write_text("ok-script==3.0.23\n", encoding="utf-8")
            (upstream_dir / "src").mkdir()
            (upstream_dir / "src" / "core.py").write_text("VALUE = 1\n", encoding="utf-8")
            po_dir_up = upstream_dir / "i18n" / "zh_CN" / "LC_MESSAGES"
            po_dir_up.mkdir(parents=True)
            base_po = _build_po_text([("Start", "开始")])
            (po_dir_up / "ok.po").write_text(base_po, encoding="utf-8")
            (po_dir_up / "ok.mo").write_bytes(sync_ci.compile_po_to_mo_bytes(base_po))

            _git(upstream_dir, "add", "-A")
            _git(upstream_dir, "commit", "-m", "Initial upstream v3.8.23")
            _git(upstream_dir, "tag", "v3.8.23")

            # Clone fork from upstream v3.8.23 and apply fork customizations
            _git(base_dir, "clone", "-q", str(upstream_dir), str(fork_dir))
            _git(fork_dir, "config", "user.email", "fork@example.com")
            _git(fork_dir, "config", "user.name", "Fork Bot")
            _git(fork_dir, "config", "core.autocrlf", "false")
            _git(fork_dir, "config", "merge.ours.driver", "true")
            _git(fork_dir, "remote", "rename", "origin", "upstream")

            (fork_dir / "pyappify.yml").write_text('name: "lunar-helper"\n', encoding="utf-8")
            (fork_dir / "deploy.txt").write_text("src\nlunar-helper.exe\nconfigs/custom_teams\n", encoding="utf-8")
            (fork_dir / "pyproject.toml").write_text(
                '[project]\nname = "lunar-helper"\ndependencies = [\n    "ok-script[ocr,qt]==3.0.23",\n]\n',
                encoding="utf-8",
            )
            (fork_dir / "setup.py").write_text(
                'import setuptools\nsetuptools.setup(name="lunar-helper", url="https://github.com/t0saki/ok-wuthering-waves-moonlight")\n',
                encoding="utf-8",
            )
            fork_po = _build_po_text([("Start", "开始"), ("Custom Rotation", "自定义轮切")])
            po_dir_fork = fork_dir / "i18n" / "zh_CN" / "LC_MESSAGES"
            (po_dir_fork / "ok.po").write_text(fork_po, encoding="utf-8")
            (po_dir_fork / "ok.mo").write_bytes(sync_ci.compile_po_to_mo_bytes(fork_po))
            _git(fork_dir, "add", "-A")
            _git(fork_dir, "commit", "-m", "Fork disguise and custom rotation setup")
            _git(fork_dir, "tag", "v3.8.23.1")

            # Upstream releases v3.8.31 touching pyappify.yml, deploy.txt, pyproject.toml, requirements.txt, and ok.po/.mo
            (upstream_dir / "pyappify.yml").write_text('name: "ok-ww"\nkeep_releases: 50\n', encoding="utf-8")
            (upstream_dir / "deploy.txt").write_text("src\nok-ww.exe\nREADME.md\n", encoding="utf-8")
            (upstream_dir / "pyproject.toml").write_text(
                '[project]\nname = "ok-ww"\ndependencies = [\n    "ok-script[ocr,qt]==3.0.30",\n]\n',
                encoding="utf-8",
            )
            (upstream_dir / "requirements.txt").write_text("ok-script==3.0.30\n", encoding="utf-8")
            (upstream_dir / "src" / "core.py").write_text("VALUE = 2\n", encoding="utf-8")
            up_po_31 = _build_po_text(
                [("Start", "启动"), ("Abyss Mode", "深塔模式")],
                revision_date="2026-12-16 08:00+0000",
            )
            (po_dir_up / "ok.po").write_text(up_po_31, encoding="utf-8")
            (po_dir_up / "ok.mo").write_bytes(sync_ci.compile_po_to_mo_bytes(up_po_31))
            _git(upstream_dir, "add", "-A")
            _git(upstream_dir, "commit", "-m", "Release v3.8.31")
            _git(upstream_dir, "tag", "v3.8.31")

            # Fetch upstream into fork and test discover_upstream_target
            _git(fork_dir, "fetch", "upstream", "--tags", "-q")
            disc = sync_ci.discover_upstream_target(fork_dir, remote="upstream")
            self.assertTrue(disc["found"])
            self.assertEqual(disc["target_ref"], "v3.8.31")
            self.assertEqual(disc["base_tag"], "v3.8.31")
            self.assertFalse(disc["already_merged"])
            self.assertTrue(disc["needs_sync"])
            self.assertEqual(disc["next_fork_tag"], "v3.8.31.1")

            # Run merge + auto_resolve_merge_tree
            _git(fork_dir, "merge", "--no-commit", "--no-ff", "v3.8.31", check=False)
            res = sync_ci.auto_resolve_merge_tree(fork_dir)
            self.assertTrue(res["clean"], f"Unexpected unresolved files: {res['unresolved_files']}")

            # Verify fork-owned files stayed ours while upstream deps & code merged cleanly
            self.assertEqual((fork_dir / "pyappify.yml").read_text(encoding="utf-8"), 'name: "lunar-helper"\n')
            self.assertIn("lunar-helper.exe", (fork_dir / "deploy.txt").read_text(encoding="utf-8"))
            pyproject_merged = (fork_dir / "pyproject.toml").read_text(encoding="utf-8")
            self.assertIn('name = "lunar-helper"', pyproject_merged)
            self.assertIn("ok-script[ocr,qt]==3.0.30", pyproject_merged)
            self.assertIn("ok-script==3.0.30", (fork_dir / "requirements.txt").read_text(encoding="utf-8"))
            self.assertIn("VALUE = 2", (fork_dir / "src" / "core.py").read_text(encoding="utf-8"))

            merged_mo = polib.mofile(str(po_dir_fork / "ok.mo"))
            mo_entries = {e.msgid: e.msgstr for e in merged_mo}
            self.assertEqual(mo_entries["Custom Rotation"], "自定义轮切")
            self.assertEqual(mo_entries["Abyss Mode"], "深塔模式")
            self.assertEqual(mo_entries["Start"], "启动")

            _git(fork_dir, "commit", "-m", "Merge upstream v3.8.31")

            # Before v3.8.31.1 is tagged (e.g. after manual conflict resolution merge),
            # discover_upstream_target must still report needs_sync=True so sync-upstream.yml
            # creates v3.8.31.1 and triggers build.yml.
            disc_pre_tag = sync_ci.discover_upstream_target(fork_dir, remote="upstream")
            self.assertTrue(disc_pre_tag["already_merged"])
            self.assertFalse(disc_pre_tag["already_released"])
            self.assertTrue(disc_pre_tag["needs_sync"])
            self.assertEqual(disc_pre_tag["next_fork_tag"], "v3.8.31.1")

            _git(fork_dir, "tag", "v3.8.31.1")
            disc_after = sync_ci.discover_upstream_target(fork_dir, remote="upstream")
            self.assertTrue(disc_after["already_merged"])
            self.assertTrue(disc_after["already_released"])
            self.assertFalse(disc_after["needs_sync"])
            self.assertEqual(disc_after["next_fork_tag"], "v3.8.31.2")

            disc_forced = sync_ci.discover_upstream_target(fork_dir, remote="upstream", force_release=True)
            self.assertTrue(disc_forced["needs_sync"])

            # Now simulate an actual source conflict on src/core.py
            (fork_dir / "src" / "core.py").write_text("VALUE = 'fork_custom'\n", encoding="utf-8")
            _git(fork_dir, "add", "src/core.py")
            _git(fork_dir, "commit", "-m", "Fork edit to src/core.py")

            (upstream_dir / "src" / "core.py").write_text("VALUE = 'upstream_v3_8_32'\n", encoding="utf-8")
            _git(upstream_dir, "add", "src/core.py")
            _git(upstream_dir, "commit", "-m", "Release v3.8.32")
            _git(upstream_dir, "tag", "v3.8.32")

            _git(fork_dir, "fetch", "upstream", "--tags", "-q")
            _git(fork_dir, "merge", "--no-commit", "--no-ff", "v3.8.32", check=False)
            conflict_res = sync_ci.auto_resolve_merge_tree(fork_dir)
            self.assertFalse(conflict_res["clean"])
            self.assertEqual(conflict_res["unresolved_files"], ["src/core.py"])

            report = sync_ci.build_diagnostic_report(
                kind="conflict",
                upstream_ref="v3.8.32",
                diagnostic_branch="sync/upstream-v3.8.32",
                target_branch="master",
                unresolved_files=conflict_res["unresolved_files"],
                resolved_files=conflict_res["resolved_files"],
                details="CONFLICT (content): Merge conflict in src/core.py",
            )
            self.assertIn("`src/core.py`", report)
            self.assertIn("sync/upstream-v3.8.32", report)
            self.assertIn(".\\fork\\sync_upstream.ps1 v3.8.32", report)

    def test_auto_resolve_preserves_entire_github_workflows_tree_for_github_token_push(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp)
            upstream_dir = base_dir / "upstream"
            fork_dir = base_dir / "fork"

            _init_git_repo(upstream_dir)
            wf_up = upstream_dir / ".github" / "workflows"
            wf_up.mkdir(parents=True)
            (wf_up / "build.yml").write_text("name: Upstream Build\n", encoding="utf-8")
            (wf_up / "docs.yml").write_text("name: Upstream Docs\n", encoding="utf-8")
            (wf_up / "issue-triage.md").write_text("# Upstream Triage v1\n", encoding="utf-8")
            (upstream_dir / "src").mkdir()
            (upstream_dir / "src" / "app.py").write_text("X = 1\n", encoding="utf-8")
            _git(upstream_dir, "add", "-A")
            _git(upstream_dir, "commit", "-m", "Upstream v3.8.23")
            _git(upstream_dir, "tag", "v3.8.23")

            _git(base_dir, "clone", "-q", str(upstream_dir), str(fork_dir))
            _git(fork_dir, "config", "user.email", "fork@example.com")
            _git(fork_dir, "config", "user.name", "Fork Bot")
            _git(fork_dir, "config", "core.autocrlf", "false")
            _git(fork_dir, "remote", "rename", "origin", "upstream")

            wf_fork = fork_dir / ".github" / "workflows"
            (wf_fork / "build.yml").write_text("name: Fork Build\n", encoding="utf-8")
            (wf_fork / "docs.yml").write_text("name: Disabled Docs\nif: ${{ false }}\n", encoding="utf-8")
            (wf_fork / "sync-upstream.yml").write_text("name: Fork Sync\n", encoding="utf-8")
            (fork_dir / "src" / "app.py").write_text("X = 'fork'\n", encoding="utf-8")
            _git(fork_dir, "add", "-A")
            _git(fork_dir, "commit", "-m", "Fork customization")

            # Upstream modifies issue-triage.md (untouched by fork), modifies build.yml,
            # deletes docs.yml, adds a new workflow + nested markdown, and conflicts on src/app.py.
            (wf_up / "build.yml").write_text("name: Upstream Build v2\n", encoding="utf-8")
            (wf_up / "docs.yml").unlink()
            (wf_up / "issue-triage.md").write_text("# Upstream Triage v2\n", encoding="utf-8")
            (wf_up / "new-upstream.yml").write_text("name: New Upstream Workflow\n", encoding="utf-8")
            (wf_up / "nested").mkdir()
            (wf_up / "nested" / "prompt.md").write_text("prompt\n", encoding="utf-8")
            (upstream_dir / "src" / "app.py").write_text("X = 'upstream_v2'\n", encoding="utf-8")
            _git(upstream_dir, "add", "-A")
            _git(upstream_dir, "commit", "-m", "Upstream v3.8.31")
            _git(upstream_dir, "tag", "v3.8.31")

            _git(fork_dir, "fetch", "upstream", "--tags", "-q")
            head_before = _git(fork_dir, "rev-parse", "HEAD").stdout.strip()
            _git(fork_dir, "merge", "--no-commit", "--no-ff", "v3.8.31", check=False)
            res = sync_ci.auto_resolve_merge_tree(fork_dir)
            self.assertFalse(res["clean"])
            self.assertEqual(res["unresolved_files"], ["src/app.py"])

            # Simulate sync-upstream.yml staging conflict commit (`git add -A` + `git commit`)
            _git(fork_dir, "add", "-A")
            _git(fork_dir, "commit", "--no-verify", "-m", "WIP conflict commit")

            # Zero diff under .github/workflows against pre-merge HEAD so GITHUB_TOKEN push succeeds
            wf_diff = _git(fork_dir, "diff", "--name-only", head_before, "HEAD", "--", ".github/workflows").stdout.strip()
            self.assertEqual(wf_diff, "", f"Expected zero .github/workflows diff, got: {wf_diff}")
            self.assertFalse((wf_fork / "new-upstream.yml").exists())
            self.assertFalse((wf_fork / "nested" / "prompt.md").exists())
            self.assertEqual((wf_fork / "issue-triage.md").read_text(encoding="utf-8"), "# Upstream Triage v1\n")

    def test_verify_fork_invariants_detects_missing_hooks_and_passes_valid_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _populate_valid_fork_tree(repo)

            ok, errors = invariants_mod.verify_repo_invariants(repo, skip_disguise=False)
            self.assertTrue(ok, f"Expected valid synthetic tree to pass, got: {errors}")

            # 1. Break disguise hook in main.py -> fails full check, passes --skip-disguise
            (repo / "main.py").write_text("from config import config\n", encoding="utf-8")
            ok_full, errs_full = invariants_mod.verify_repo_invariants(repo, skip_disguise=False)
            self.assertFalse(ok_full)
            self.assertTrue(any("main.py" in e for e in errs_full))
            ok_skip, errs_skip = invariants_mod.verify_repo_invariants(repo, skip_disguise=True)
            self.assertTrue(ok_skip, f"Expected --skip-disguise to pass, got: {errs_skip}")

            # Restore main.py, then break BaseCombatTask apply_team_char_classes call
            _populate_valid_fork_tree(repo)
            (repo / "src" / "task" / "BaseCombatTask.py").write_text(
                "class BaseCombatTask:\n    def load_chars(self): pass\n",
                encoding="utf-8",
            )
            ok_combat, errs_combat = invariants_mod.verify_repo_invariants(repo, skip_disguise=True)
            self.assertFalse(ok_combat)
            self.assertTrue(any("BaseCombatTask.py" in e for e in errs_combat))

            # Restore, then leak mirrorchyan/ok-oldking into pyappify.yml
            _populate_valid_fork_tree(repo)
            (repo / "pyappify.yml").write_text(
                'name: "ok-ww"\nwebsite: "https://github.com/ok-oldking/ok-wuthering-waves"\n',
                encoding="utf-8",
            )
            ok_pya, errs_pya = invariants_mod.verify_repo_invariants(repo, skip_disguise=True)
            self.assertFalse(ok_pya)
            self.assertTrue(any("ok-oldking" in e for e in errs_pya))

            # Restore, then break deploy.txt
            _populate_valid_fork_tree(repo)
            (repo / "deploy.txt").write_text("src\nok-ww.exe\n", encoding="utf-8")
            ok_dep, errs_dep = invariants_mod.verify_repo_invariants(repo, skip_disguise=True)
            self.assertFalse(ok_dep)
            self.assertTrue(any("lunar-helper.exe" in e for e in errs_dep))
            self.assertTrue(any("configs/custom_teams" in e for e in errs_dep))
            self.assertTrue(any("ok-ww.exe" in e for e in errs_dep))

    def test_repo_workflows_and_packaging_configs_are_valid(self):
        # Verify real repo packaging & CI files (without requiring disguise-author files yet)
        ok, errors = invariants_mod.verify_repo_invariants(ROOT, skip_disguise=True)
        self.assertTrue(ok, f"Repo invariants (skip_disguise=True) failed: {errors}")

        discovered_tests = safe_runner_mod.discover_test_files([])
        self.assertIn("tests/TestUpstreamSync.py", discovered_tests)
        self.assertIn("tests/test_generate_release_notes.py", discovered_tests)
        self.assertNotIn("tests/harness_fake_combat.py", discovered_tests)

        for wf_rel in (
            ".github/workflows/build.yml",
            ".github/workflows/test.yml",
            ".github/workflows/sync-upstream.yml",
        ):
            content = (ROOT / wf_rel).read_text(encoding="utf-8")
            self.assertIn("core.longpaths true", content, f"{wf_rel} must set core.longpaths true")
            self.assertLess(
                content.index("core.longpaths true"),
                content.index("actions/checkout@v4"),
                f"{wf_rel} must enable core.longpaths BEFORE actions/checkout",
            )

        build_wf = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
        self.assertIn("package_zip: false", build_wf)
        self.assertIn("*-http-update.exe", build_wf)
        self.assertIn("prepare_packaging_tree.py", build_wf)

        sync_wf = (ROOT / ".github/workflows/sync-upstream.yml").read_text(encoding="utf-8")
        self.assertIn("$PSNativeCommandUseErrorActionPreference = $false", sync_wf)
        self.assertNotIn("*>&1 | Tee-Object", sync_wf)

        for disabled_rel in (
            ".github/workflows/mirrorchyan_uploading.yml",
            ".github/workflows/mirrorchyan_release_note.yml",
            ".github/workflows/sign_exe.yml",
            ".github/workflows/close_stale_issues.yml",
            ".github/workflows/sync_issue_labels.yml",
            ".github/workflows/docs.yml",
            ".github/workflows/pull-request-review.lock.yml",
        ):
            content = (ROOT / disabled_rel).read_text(encoding="utf-8")
            self.assertNotIn("schedule:", content, f"{disabled_rel} still has a schedule trigger")
            self.assertIn("if: ${{ false }}", content, f"{disabled_rel} must guard jobs with if: ${{{{ false }}}}")

    def test_prepare_packaging_tree_prunes_ok_templates_and_keeps_only_deploy_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "pkg_repo"
            _init_git_repo(repo)

            # Populate deploy.txt, .gitignore, .update_repo_gitignore
            (repo / "deploy.txt").write_text(
                (ROOT / "deploy.txt").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (repo / ".gitignore").write_text("configs/\nok/\npyappify\n", encoding="utf-8")
            (repo / ".update_repo_gitignore").write_text(
                (ROOT / ".update_repo_gitignore").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            # Tracked runtime files
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text("APP = True\n", encoding="utf-8")
            (repo / "src" / "__pycache__").mkdir()
            (repo / "src" / "__pycache__" / "app.cpython-312.pyc").write_bytes(b"pyc")
            (repo / "assets").mkdir()
            (repo / "assets" / "model.onnx").write_bytes(b"onnx")
            (repo / "icons").mkdir()
            (repo / "icons" / "icon.png").write_bytes(b"png")
            (repo / "i18n").mkdir()
            (repo / "i18n" / "ok.mo").write_bytes(b"mo")
            (repo / "readme").mkdir()
            (repo / "readme" / "guide.md").write_text("guide\n", encoding="utf-8")
            (repo / "configs" / "custom_teams" / "TeamA").mkdir(parents=True)
            (repo / "configs" / "custom_teams" / "TeamA" / "team.json").write_text("{}", encoding="utf-8")
            (repo / "config.py").write_text('version = "v3.8.31.1"\n', encoding="utf-8")
            (repo / "main.py").write_text("pass\n", encoding="utf-8")
            (repo / "main_debug.py").write_text("pass\n", encoding="utf-8")
            (repo / "pyappify.yml").write_text('name: "lunar-helper"\n', encoding="utf-8")
            (repo / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")
            (repo / "README.md").write_text("# Lunar Helper\n", encoding="utf-8")
            (repo / "CHANGELOG.md").write_text("# Changelog\n", encoding="utf-8")
            (repo / "CHANGELOG.zh-CN.md").write_text("# Changelog\n", encoding="utf-8")

            # Tracked non-runtime bloat (ok_templates, tests, .github, setup.py, etc.)
            (repo / "ok_templates").mkdir()
            (repo / "ok_templates" / "giant_template.png").write_bytes(b"x" * 4096)
            (repo / "tests").mkdir()
            (repo / "tests" / "TestFoo.py").write_text("pass\n", encoding="utf-8")
            (repo / ".github" / "workflows").mkdir(parents=True)
            (repo / ".github" / "workflows" / "build.yml").write_text("name: CI\n", encoding="utf-8")
            (repo / "setup.py").write_text("pass\n", encoding="utf-8")
            (repo / "run_test.py").write_text("pass\n", encoding="utf-8")

            _git(repo, "add", "-f", "-A")
            _git(repo, "commit", "-m", "Release v3.8.31.1")
            _git(repo, "tag", "v3.8.31.1")

            # Untracked local user config + inlined ok/ and pyappify/ created during build
            (repo / "configs" / "Basic Options.json").write_text("{}", encoding="utf-8")
            (repo / "ok").mkdir()
            (repo / "ok" / "__init__.py").write_text("OK = 1\n", encoding="utf-8")
            (repo / "pyappify").mkdir()
            (repo / "pyappify" / "__init__.py").write_text("PYA = 1\n", encoding="utf-8")

            summary = prep_pkg_mod.prepare_packaging_tree(repo)
            files = set(summary["files"])

            self.assertIn("ok/__init__.py", files)
            self.assertIn("pyappify/__init__.py", files)
            self.assertIn("src/app.py", files)
            self.assertIn("configs/custom_teams/TeamA/team.json", files)
            self.assertIn("assets/model.onnx", files)
            self.assertNotIn("ok_templates/giant_template.png", files)
            self.assertNotIn("configs/Basic Options.json", files)
            self.assertNotIn("tests/TestFoo.py", files)
            self.assertNotIn(".github/workflows/build.yml", files)
            self.assertNotIn("setup.py", files)
            self.assertNotIn("deploy.txt", files)
            self.assertFalse((repo / "ok_templates").exists())
            self.assertFalse((repo / "src" / "__pycache__").exists())


if __name__ == "__main__":
    unittest.main()
