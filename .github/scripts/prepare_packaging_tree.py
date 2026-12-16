"""Prune a release checkout down to the exact runtime allowlist in deploy.txt.

Used by `.github/workflows/build.yml` right before `pyappify-action` snapshots
the local source tree (`use_git_url: false`). Keeping non-runtime assets such as
`ok_templates/` (~900 MB of raw dev template PNGs) bloats `-full-*.zip` from
~260 MB to >1.1 GB and pushes the NSIS installer datablock past NSIS's 32-bit
2 GB mmap limit (`Internal compiler error #12345`).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Sequence

PYAPPIFY_SKIPPED_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "pyappify_dist",
        "pyappify_release_notes.md",
    }
)

FORBIDDEN_TOP_LEVEL_DIRS = frozenset(
    {
        "ok_templates",
        "tests",
        "docs",
        "fork",
        ".github",
        ".agents",
        ".codex",
        "src-win-launcher",
    }
)

REQUIRED_DEPLOY_ENTRIES = (
    "src",
    "ok",
    "pyappify",
    "config.py",
    "main.py",
    "pyappify.yml",
    "requirements.txt",
)

UNIGNORE_INLINED_PATTERNS = frozenset({"ok", "ok/", "pyappify", "pyappify/"})


def _handle_remove_readonly(func, path, _exc_info) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _remove_path(target: Path) -> None:
    if target.is_symlink() or target.is_file():
        try:
            target.unlink()
        except PermissionError:
            os.chmod(target, stat.S_IWRITE)
            target.unlink()
    elif target.is_dir():
        shutil.rmtree(target, onerror=_handle_remove_readonly)


def _strip_bytecode(directory: Path) -> None:
    for root, dirs, files in os.walk(directory, topdown=True):
        root_path = Path(root)
        for dname in list(dirs):
            if dname == "__pycache__":
                _remove_path(root_path / dname)
                dirs.remove(dname)
        for fname in files:
            if fname.endswith((".pyc", ".pyo")):
                _remove_path(root_path / fname)


def parse_deploy_entries(deploy_list_path: Path) -> list[str]:
    if not deploy_list_path.is_file():
        raise FileNotFoundError(f"Missing deploy allowlist: {deploy_list_path}")
    entries: list[str] = []
    seen: set[str] = set()
    for raw_line in deploy_list_path.read_text(encoding="utf-8").splitlines():
        cleaned = raw_line.strip().replace("\\", "/").strip("/")
        if not cleaned or cleaned.startswith("#"):
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            entries.append(cleaned)
    if not entries:
        raise ValueError(f"Deploy allowlist is empty: {deploy_list_path}")
    missing_required = [req for req in REQUIRED_DEPLOY_ENTRIES if req not in seen]
    if missing_required:
        raise ValueError(
            f"deploy.txt is missing required runtime entries: {', '.join(missing_required)}"
        )
    return entries


def rewrite_packaging_gitignore(repo_dir: Path, update_gitignore_path: Path | None = None) -> None:
    source_path = (
        update_gitignore_path
        if update_gitignore_path is not None and update_gitignore_path.is_file()
        else (repo_dir / ".update_repo_gitignore")
    )
    target_gitignore = repo_dir / ".gitignore"
    if source_path.is_file():
        raw_lines = source_path.read_text(encoding="utf-8").splitlines()
    elif target_gitignore.is_file():
        raw_lines = target_gitignore.read_text(encoding="utf-8").splitlines()
    else:
        raw_lines = ["__pycache__/", "**/__pycache__/", "*.pyc", ".venv", "logs/", "**/logs/"]

    filtered = [line for line in raw_lines if line.strip() not in UNIGNORE_INLINED_PATTERNS]
    target_gitignore.write_text("\n".join(filtered) + "\n", encoding="utf-8")


def _prune_directory(current_dir: Path, rel_prefix: str, allow_entries: Sequence[str]) -> list[str]:
    removed: list[str] = []
    for child in sorted(current_dir.iterdir(), key=lambda p: p.name):
        child_rel = f"{rel_prefix}/{child.name}".lstrip("/")
        if child_rel in {".git", ".gitignore"}:
            continue
        if child.name == "__pycache__" or (child.is_file() and child.suffix in {".pyc", ".pyo"}):
            _remove_path(child)
            removed.append(child_rel)
            continue

        is_allowed = any(
            child_rel == entry or child_rel.startswith(f"{entry}/") for entry in allow_entries
        )
        if is_allowed:
            if child.is_dir() and not child.is_symlink():
                _strip_bytecode(child)
            continue

        is_ancestor_of_allowed = (
            child.is_dir()
            and not child.is_symlink()
            and any(entry.startswith(f"{child_rel}/") for entry in allow_entries)
        )
        if is_ancestor_of_allowed:
            removed.extend(_prune_directory(child, child_rel, allow_entries))
            continue

        _remove_path(child)
        removed.append(child_rel)
    return removed


def list_packaged_files(repo_dir: Path) -> list[str]:
    """Mirror pyappify-action's listSourceFiles() resolution on a git worktree."""
    git_dir = repo_dir / ".git"
    if git_dir.exists():
        res = subprocess.run(
            [
                "git",
                "-c",
                "core.quotepath=false",
                "-C",
                str(repo_dir),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=False,
        )
        if res.returncode == 0:
            candidates = [
                raw.decode("utf-8", errors="replace")
                for raw in res.stdout.split(b"\0")
                if raw
            ]
            selected: list[str] = []
            for rel in sorted(set(candidates)):
                parts = rel.split("/")
                if any(part in PYAPPIFY_SKIPPED_NAMES for part in parts):
                    continue
                full = repo_dir / rel
                if full.is_file() and not full.is_symlink():
                    selected.append(rel)
            return selected

    # Non-git directory fallback
    walked: list[str] = []
    for root, dirs, files in os.walk(repo_dir, topdown=True):
        dirs[:] = [d for d in dirs if d not in PYAPPIFY_SKIPPED_NAMES]
        rel_root = Path(root).relative_to(repo_dir).as_posix()
        for fname in files:
            if fname in PYAPPIFY_SKIPPED_NAMES:
                continue
            rel = fname if rel_root == "." else f"{rel_root}/{fname}"
            walked.append(rel)
    return sorted(walked)


def prepare_packaging_tree(
    repo_dir: Path,
    deploy_list_path: Path | None = None,
    update_gitignore_path: Path | None = None,
    max_size_mb: float = 250.0,
) -> dict[str, object]:
    repo_dir = repo_dir.resolve()
    deploy_file = deploy_list_path or (repo_dir / "deploy.txt")
    allow_entries = parse_deploy_entries(deploy_file)
    rewrite_packaging_gitignore(repo_dir, update_gitignore_path=update_gitignore_path)
    removed = _prune_directory(repo_dir, "", allow_entries)

    files = list_packaged_files(repo_dir)
    ok_files = [f for f in files if f.startswith("ok/")]
    pyappify_files = [f for f in files if f.startswith("pyappify/")]
    src_files = [f for f in files if f.startswith("src/")]
    forbidden_files = [f for f in files if f.split("/")[0] in FORBIDDEN_TOP_LEVEL_DIRS]

    if not ok_files or not pyappify_files:
        raise RuntimeError(
            f"Inlined ok/ ({len(ok_files)}) or pyappify/ ({len(pyappify_files)}) "
            "files are not visible to git ls-files for local-source packaging!"
        )
    if not src_files:
        raise RuntimeError("No src/ files remained after pruning packaging workspace!")
    if forbidden_files:
        raise RuntimeError(
            f"Non-runtime directories leaked into packaging file list: {forbidden_files[:10]}"
        )

    total_bytes = sum((repo_dir / f).stat().st_size for f in files)
    total_mb = total_bytes / (1024 * 1024)
    if total_mb > max_size_mb:
        raise RuntimeError(
            f"Packaged source tree is {total_mb:.2f} MB (exceeds {max_size_mb:.2f} MB safety cap); "
            "refusing to build bloated archive / overflow NSIS 2 GB datablock."
        )

    return {
        "files": files,
        "ok_count": len(ok_files),
        "pyappify_count": len(pyappify_files),
        "src_count": len(src_files),
        "removed": removed,
        "total_bytes": total_bytes,
        "total_mb": total_mb,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prune workspace to deploy.txt allowlist for packaging.")
    parser.add_argument("--repo-dir", default=".", help="Path to packaging checkout root")
    parser.add_argument("--deploy-list", default="", help="Optional path to deploy.txt")
    parser.add_argument("--update-gitignore", default="", help="Optional path to .update_repo_gitignore")
    parser.add_argument(
        "--max-size-mb",
        type=float,
        default=250.0,
        help="Maximum allowed total packaged source tree size in MB (default: 250.0)",
    )
    args = parser.parse_args(argv)

    repo_dir = Path(args.repo_dir)
    deploy_list = Path(args.deploy_list) if args.deploy_list else None
    update_gi = Path(args.update_gitignore) if args.update_gitignore else None

    summary = prepare_packaging_tree(
        repo_dir=repo_dir,
        deploy_list_path=deploy_list,
        update_gitignore_path=update_gi,
        max_size_mb=args.max_size_mb,
    )
    print(
        f"Pruned {len(summary['removed'])} non-deploy entries; "
        f"packaged files={len(summary['files'])} "
        f"(src={summary['src_count']}, ok={summary['ok_count']}, pyappify={summary['pyappify_count']}), "
        f"total={summary['total_mb']:.2f} MB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
