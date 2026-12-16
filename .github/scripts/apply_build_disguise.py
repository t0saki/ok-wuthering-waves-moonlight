"""Scrub hardcoded ok-script runtime fingerprint literals inside an inlined ./ok/ tree."""

from __future__ import annotations

import argparse
import ast
import hashlib
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

SKIP_RELATIVE_PATHS = {
    Path("update/inline_ok_requirements.py"),
    Path("ui/qt/resources.py"),
}

FORBIDDEN_STRING_SUBSTRINGS = (
    "ok-script.Win32GdiOverlay",
    "ok-script-",
    "ok-kit-icons",
    "ok-script.log",
    "ok-script.SystemNotifier.",
    "<Author>ok-script</Author>",
    "[ok-original-name]",
    "ok_task_sync_",
    "OkScript_ChildAgent_",
    "ok-script/child-session/localhost",
)


def _brand_token(brand: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", brand or "")
    return "".join(token[:1].upper() + token[1:] for token in tokens) or "LunarHelper"


def _py_escape_single(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'")


def _py_escape_double(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _build_replacements(slug: str, brand: str) -> list[tuple[re.Pattern[str], str]]:
    overlay_hash = hashlib.md5(f"{slug}:overlay".encode("utf-8")).hexdigest()[:8].upper()
    overlay_class = f"LayeredCanvas.{overlay_hash}"
    brand_token = _brand_token(brand)
    underscore_slug = slug.replace("-", "_")
    brand_dq = _py_escape_double(brand)
    brand_sq = _py_escape_single(brand)
    brand_xml = xml_escape(brand)

    rules: list[tuple[str, str]] = [
        # 1. Win32 overlay class literal
        (r"(['\"])ok-script\.Win32GdiOverlay\1", f'"{overlay_class}"'),
        # 2. Headless system notifier class & AppUserModelID prefix
        (r"ok-script\.SystemNotifier\.", f"{slug}.SystemNotifier."),
        (r'(["\'])ok-script\.\1', f'"{brand_token}.DesktopApp."'),
        # 3. Child session mutex, WinCred target, Startup shortcut, SYSTEM task, %LOCALAPPDATA% dir
        (r"ok-script-child-session-agent-", f"{slug}-child-session-agent-"),
        (r"ok-script-child-session-", f"{slug}-child-session-"),
        (r"ok-script/child-session/localhost", f"{slug}/child-session/localhost"),
        (r"OkScript_ChildAgent_", f"{brand_token}_ChildAgent_"),
        (
            r"(['\"])ok-script\1(\s*,\s*['\"]child_session['\"])",
            rf"'{slug}'\2",
        ),
        (
            r"(['\"])ok-script child session sign-in\1",
            f"'{brand_sq} child session sign-in'",
        ),
        (
            r"(['\"])ok-script child session agent \(exits outside a child session\)\1",
            f"'{brand_sq} child session agent (exits outside a child session)'",
        ),
        # 4. Generic ok-script-* temp/lock/source prefixes (including inside f-strings)
        (r"ok-script-", f"{slug}-"),
        # 5. Stylesheet SVG temp cache folder
        (r"(['\"])ok-kit-icons\1", f'"{slug}-ui-icons"'),
        # 6. Logger default name='ok-script' and LogPage ok-script.log
        (r"\bname\s*=\s*['\"]ok-script['\"]", f"name='{slug}'"),
        (r"ok-script\.log", f"{slug}.log"),
        # 7. Windows Task Scheduler XML author, tag, fallback root, and temp XML prefix
        (r"<Author>ok-script</Author>", f"<Author>{brand_xml}</Author>"),
        (r"\[ok-original-name\]", f"[{slug}-original-name]"),
        (r"ok_task_sync_", f"{underscore_slug}_task_sync_"),
        (r'(["\'])\\\\ok-script\1', f'"\\\\\\\\{brand_dq}"'),
        (
            r'(["\']gui_title["\']\s*[:,]\s*)["\']ok-script["\']',
            rf'\1"{brand_dq}"',
        ),
        # 8. Notification / diagnostics fallback app_name defaults
        (r'\bapp_name\s*=\s*["\']ok-script["\']', f'app_name="{brand_dq}"'),
        (r'(\bor\s+)["\']ok-script["\']', rf'\1"{brand_dq}"'),
        (r'(["\'])ok-script Notification\1', f'"{brand_dq} Notification"'),
        # 9. Legacy shortcut exe glob
        (r'(["\'])ok\*\.exe\1', f'"{slug}*.exe"'),
    ]
    return [(re.compile(pattern), repl) for pattern, repl in rules]


def _should_skip(rel_path: Path) -> bool:
    normalized = Path(rel_path.as_posix())
    return normalized in SKIP_RELATIVE_PATHS


def _is_qt_rcc_resource_module(source: str) -> bool:
    """Detect compiled PySide6/Qt RCC resource modules whose binary blobs must never be regex-mutated."""
    stripped = source.lstrip()
    return (
        stripped.startswith("# Resource object code (Python 3)")
        or 'qt_resource_data = b"' in source
        or "qt_resource_data = b'" in source
    )


def _find_forbidden_in_tree(tree: ast.AST, rel_path: Path) -> list[str]:
    issues: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "config_logger":
            for default_node in node.args.defaults:
                if isinstance(default_node, ast.Constant) and default_node.value == "ok-script":
                    issues.append(
                        f"{rel_path}:{default_node.lineno}: unscrubbed config_logger default name='ok-script'"
                    )
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            for needle in FORBIDDEN_STRING_SUBSTRINGS:
                if needle in val:
                    issues.append(f"{rel_path}:{node.lineno}: forbidden literal {needle!r} in {val!r}")
    return issues


def verify_ok_tree(ok_dir: Path) -> list[str]:
    """Validate AST syntax and verify zero forbidden fingerprint literals remain in ok_dir."""
    ok_dir = Path(ok_dir)
    if not ok_dir.is_dir():
        return [f"ok directory does not exist: {ok_dir}"]

    py_files = sorted(ok_dir.rglob("*.py"))
    if not py_files:
        return [f"no Python files found under: {ok_dir}"]

    issues: list[str] = []
    for py_file in py_files:
        rel_path = py_file.relative_to(ok_dir)
        try:
            source = py_file.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            issues.append(f"{rel_path}: UTF-8 decode error: {exc}")
            continue
        try:
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError as exc:
            issues.append(f"{rel_path}:{exc.lineno}: SyntaxError: {exc.msg}")
            continue
        if not _should_skip(rel_path) and not _is_qt_rcc_resource_module(source):
            issues.extend(_find_forbidden_in_tree(tree, rel_path))
    return issues


def scrub_ok_tree(ok_dir: Path, slug: str = "lunar-helper", brand: str = "Lunar Helper") -> list[Path]:
    """Scrub hardcoded fingerprint literals in ok_dir, AST-validating every touched Python file."""
    ok_dir = Path(ok_dir)
    if not ok_dir.is_dir():
        raise FileNotFoundError(f"ok directory does not exist: {ok_dir}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug or ""):
        raise ValueError(f"Invalid --slug {slug!r}; expected lowercase ASCII [a-z0-9_-]+")
    if not (brand or "").strip():
        raise ValueError("--brand must be non-empty")

    compiled_rules = _build_replacements(slug, brand.strip())
    touched: list[Path] = []

    for py_file in sorted(ok_dir.rglob("*.py")):
        rel_path = py_file.relative_to(ok_dir)
        if _should_skip(rel_path):
            continue
        with py_file.open("r", encoding="utf-8", newline="") as handle:
            original = handle.read()

        if _is_qt_rcc_resource_module(original):
            continue

        updated = original
        for pattern, replacement in compiled_rules:
            updated = pattern.sub(replacement, updated)

        if updated != original:
            # Validate Python AST before writing so invalid syntax can never be persisted.
            ast.parse(updated, filename=str(py_file))
            with py_file.open("w", encoding="utf-8", newline="") as handle:
                handle.write(updated)
            touched.append(rel_path)

    issues = verify_ok_tree(ok_dir)
    if issues:
        joined = "\n  ".join(issues)
        raise RuntimeError(f"Post-scrub verification failed:\n  {joined}")

    return touched


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrub hardcoded ok-script fingerprint literals from an inlined ./ok directory."
    )
    parser.add_argument("--ok-dir", default="./ok", help="Path to the inlined ok package directory.")
    parser.add_argument("--slug", default="lunar-helper", help="Lowercase ASCII app slug.")
    parser.add_argument("--brand", default="Lunar Helper", help="Display brand name.")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Read-only verification mode: fail if any forbidden literals or syntax errors exist.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    ok_dir = Path(args.ok_dir)

    if args.verify:
        issues = verify_ok_tree(ok_dir)
        if issues:
            for issue in issues:
                print(f"[FAIL] {issue}", file=sys.stderr)
            return 1
        print(f"[OK] Verified {ok_dir} (0 forbidden literals, all Python files AST-valid).")
        return 0

    try:
        touched = scrub_ok_tree(ok_dir, slug=args.slug, brand=args.brand)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(
        f"[OK] Scrubbed {len(touched)} file(s) in {ok_dir} "
        f"(slug={args.slug!r}, brand={args.brand!r}); AST & post-scrub verification passed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
