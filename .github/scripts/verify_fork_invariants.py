"""Verify critical downstream fork invariants after upstream merges and before releases.

Checks:
1. CustomCharLoader hooks in src/char/CharFactory.py & src/task/BaseCombatTask.py
2. CharacterCodeTab registration in config.py & src/gui/CharacterCodeTab.py
3. Disguise hooks across src/disguise.py, config.py, main.py, src/globals.py, and
   pyproject.toml (enabled by default; skippable via --skip-disguise for isolated
   pre-integration checks)
4. pyappify.yml (name == 'lunar-helper', t0saki/ok-wuthering-waves-moonlight sources,
   no mirrorchyan / okww / ok-oldking / cnb.cool leaks)
5. deploy.txt (lunar-helper.exe, configs/custom_teams, no ok-ww.exe)
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import sys
from typing import Sequence

APP_SLUG = "lunar-helper"
FORK_REPO = "t0saki/ok-wuthering-waves-moonlight"
FORBIDDEN_UPDATER_TOKENS = ("mirrorchyan", "okww", "ok-oldking", "cnb.cool")


def _parse_python(path: Path, rel_label: str, errors: list[str]) -> ast.Module | None:
    if not path.is_file():
        errors.append(f"Missing required Python file: {rel_label}")
        return None
    try:
        source = path.read_text(encoding="utf-8")
        return ast.parse(source, filename=rel_label)
    except SyntaxError as exc:
        errors.append(f"SyntaxError in {rel_label}: {exc}")
        return None


def _imported_names_from(tree: ast.AST, module_name: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == module_name:
            for alias in node.names:
                names.add(alias.name)
    return names


def _defined_function_names(tree: ast.AST) -> set[str]:
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _called_names(tree: ast.AST) -> set[str]:
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)
    return called


def _verify_custom_char_hooks(repo_dir: Path, errors: list[str]) -> None:
    loader_path = repo_dir / "src" / "char" / "CustomCharLoader.py"
    _parse_python(loader_path, "src/char/CustomCharLoader.py", errors)

    factory_path = repo_dir / "src" / "char" / "CharFactory.py"
    factory_tree = _parse_python(factory_path, "src/char/CharFactory.py", errors)
    if factory_tree is not None:
        imported = _imported_names_from(factory_tree, "src.char.CustomCharLoader")
        for required_sym in (
            "build_team_char",
            "is_guarded_team_char",
            "normalize_team",
            "resolve_team_char_class",
        ):
            if required_sym not in imported:
                errors.append(
                    f"src/char/CharFactory.py does not import {required_sym} from src.char.CustomCharLoader"
                )
        if "apply_team_char_classes" not in _defined_function_names(factory_tree):
            errors.append("src/char/CharFactory.py is missing def apply_team_char_classes(...)")

    combat_path = repo_dir / "src" / "task" / "BaseCombatTask.py"
    combat_tree = _parse_python(combat_path, "src/task/BaseCombatTask.py", errors)
    if combat_tree is not None:
        imported_cf = _imported_names_from(combat_tree, "src.char.CharFactory")
        if "apply_team_char_classes" not in imported_cf:
            errors.append(
                "src/task/BaseCombatTask.py does not import apply_team_char_classes from src.char.CharFactory"
            )
        if "apply_team_char_classes" not in _called_names(combat_tree):
            errors.append("src/task/BaseCombatTask.py never calls apply_team_char_classes(...)")


def _verify_character_code_tab(repo_dir: Path, errors: list[str]) -> ast.Module | None:
    tab_path = repo_dir / "src" / "gui" / "CharacterCodeTab.py"
    _parse_python(tab_path, "src/gui/CharacterCodeTab.py", errors)

    config_path = repo_dir / "config.py"
    config_tree = _parse_python(config_path, "config.py", errors)
    if config_tree is None:
        return None

    config_text = config_path.read_text(encoding="utf-8")
    if not re.search(r'(?m)^version\s*=\s*["\'][^"\']+["\']', config_text):
        errors.append("config.py is missing top-level 'version = \"...\"' needed by inline_ok_requirements")
    if "src.gui.CharacterCodeTab" not in config_text or "CharacterCodeTab" not in config_text:
        errors.append("config.py custom_tabs is missing ['src.gui.CharacterCodeTab', 'CharacterCodeTab']")
    return config_tree


def _verify_disguise_hooks(
    repo_dir: Path,
    config_tree: ast.Module | None,
    errors: list[str],
) -> None:
    disguise_path = repo_dir / "src" / "disguise.py"
    disguise_tree = _parse_python(disguise_path, "src/disguise.py", errors)
    if disguise_tree is not None:
        funcs = _defined_function_names(disguise_tree)
        for fn in ("apply_config_disguise", "apply_runtime_disguise", "apply_window_disguise"):
            if fn not in funcs:
                errors.append(f"src/disguise.py is missing def {fn}(...)")

    if config_tree is not None:
        imported_cfg = _imported_names_from(config_tree, "src.disguise")
        called_cfg = _called_names(config_tree)
        if "apply_config_disguise" not in imported_cfg or "apply_config_disguise" not in called_cfg:
            errors.append("config.py must import and call apply_config_disguise(config) from src.disguise")

    main_path = repo_dir / "main.py"
    main_tree = _parse_python(main_path, "main.py", errors)
    if main_tree is not None:
        imported_main = _imported_names_from(main_tree, "src.disguise")
        called_main = _called_names(main_tree)
        if "apply_runtime_disguise" not in imported_main or "apply_runtime_disguise" not in called_main:
            errors.append("main.py must import and call apply_runtime_disguise(config) from src.disguise")

    globals_path = repo_dir / "src" / "globals.py"
    globals_tree = _parse_python(globals_path, "src/globals.py", errors)
    if globals_tree is not None:
        funcs_g = _defined_function_names(globals_tree)
        called_g = _called_names(globals_tree)
        if "on_show_main_window" not in funcs_g:
            errors.append("src/globals.py Globals is missing def on_show_main_window(self, main_window)")
        if "apply_window_disguise" not in called_g:
            errors.append("src/globals.py does not delegate to apply_window_disguise(...)")

    pyproject_path = repo_dir / "pyproject.toml"
    if pyproject_path.is_file():
        pyproject_text = pyproject_path.read_text(encoding="utf-8")
        if not re.search(rf'(?m)^\s*name\s*=\s*"{re.escape(APP_SLUG)}"\s*$', pyproject_text):
            errors.append(f'pyproject.toml [project] name is not "{APP_SLUG}"')


def _verify_pyappify_yml(repo_dir: Path, errors: list[str]) -> None:
    yml_path = repo_dir / "pyappify.yml"
    if not yml_path.is_file():
        errors.append("Missing required file: pyappify.yml")
        return

    raw = yml_path.read_text(encoding="utf-8")
    lower = raw.casefold()
    for forbidden in FORBIDDEN_UPDATER_TOKENS:
        if forbidden.casefold() in lower:
            errors.append(f"pyappify.yml contains forbidden upstream identifier {forbidden!r}")

    data = None
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(raw)
    except ImportError:
        data = None
    except Exception as exc:
        errors.append(f"pyappify.yml failed YAML parsing: {exc}")
        return

    if isinstance(data, dict):
        if data.get("name") != APP_SLUG:
            errors.append(f"pyappify.yml name must be {APP_SLUG!r}, got {data.get('name')!r}")
        website = str(data.get("website") or "")
        if FORK_REPO not in website:
            errors.append(f"pyappify.yml website must reference {FORK_REPO!r}, got {website!r}")
        profiles = data.get("profiles")
        if not isinstance(profiles, list) or not profiles:
            errors.append("pyappify.yml must define non-empty profiles list")
        else:
            for idx, profile in enumerate(profiles):
                if not isinstance(profile, dict):
                    errors.append(f"pyappify.yml profiles[{idx}] must be a mapping")
                    continue
                pname = profile.get("name", f"#{idx}")
                git_url = str(profile.get("git_url") or "")
                if FORK_REPO not in git_url:
                    errors.append(f"pyappify.yml profile {pname!r} git_url must target {FORK_REPO!r}")
                sources = (profile.get("update") or {}).get("sources") if isinstance(profile.get("update"), dict) else None
                if not isinstance(sources, list) or not sources:
                    errors.append(f"pyappify.yml profile {pname!r} is missing update.sources")
                else:
                    has_fork_github = any(
                        isinstance(s, dict)
                        and s.get("type") == "github"
                        and s.get("repo") == FORK_REPO
                        for s in sources
                    )
                    if not has_fork_github:
                        errors.append(
                            f"pyappify.yml profile {pname!r} update.sources must include github repo {FORK_REPO!r}"
                        )
    else:
        # Regex fallback when PyYAML is not installed
        if not re.search(rf'(?m)^name:\s*["\']?{re.escape(APP_SLUG)}["\']?\s*$', raw):
            errors.append(f"pyappify.yml name must be {APP_SLUG!r}")
        if FORK_REPO not in raw:
            errors.append(f"pyappify.yml must reference {FORK_REPO!r}")


def _verify_deploy_txt(repo_dir: Path, errors: list[str]) -> None:
    deploy_path = repo_dir / "deploy.txt"
    if not deploy_path.is_file():
        errors.append("Missing required file: deploy.txt")
        return

    entries = {
        line.strip().replace("\\", "/").strip("/")
        for line in deploy_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    if f"{APP_SLUG}.exe" not in entries:
        errors.append(f"deploy.txt is missing '{APP_SLUG}.exe'")
    if "configs/custom_teams" not in entries:
        errors.append("deploy.txt is missing 'configs/custom_teams'")
    if "ok-ww.exe" in entries:
        errors.append("deploy.txt still contains upstream 'ok-ww.exe'")


def verify_repo_invariants(
    repo_dir: Path,
    skip_disguise: bool = False,
) -> tuple[bool, list[str]]:
    """Run all fork invariant checks against ``repo_dir`` and return ``(ok, errors)``."""
    errors: list[str] = []
    _verify_custom_char_hooks(repo_dir, errors)
    config_tree = _verify_character_code_tab(repo_dir, errors)
    if not skip_disguise:
        _verify_disguise_hooks(repo_dir, config_tree, errors)
    _verify_pyappify_yml(repo_dir, errors)
    _verify_deploy_txt(repo_dir, errors)
    return (len(errors) == 0), errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify downstream fork invariants.")
    parser.add_argument("--repo-dir", default=".", help="Path to repository root")
    parser.add_argument(
        "--skip-disguise",
        action="store_true",
        help="Skip disguise hook checks (for isolated pre-integration testing)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    repo_dir = Path(args.repo_dir).resolve()
    ok, errors = verify_repo_invariants(repo_dir, skip_disguise=args.skip_disguise)

    if args.json:
        print(json.dumps({"ok": ok, "errors": errors}, indent=2))
    elif ok:
        mode = " (disguise checks skipped)" if args.skip_disguise else ""
        print(f"All fork invariants verified{mode}.")
    else:
        print(f"Fork invariant check FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
