"""CI and local helpers for automated upstream ok-wuthering-waves synchronization.

Provides deterministic tag discovery, 4-part fork version computation verified
against pyappify's version rules, fork-owned file & metadata reconciliation,
polib-based gettext .po/.mo auto-merging and compilation, localized CHANGELOG*.md
section cloning, and structured conflict/failure Markdown diagnostics.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Iterable, Sequence

APP_SLUG = "lunar-helper"
APP_BRAND = "Lunar Helper"
FORK_REPO = "t0saki/ok-wuthering-waves-moonlight"
FORK_REPO_URL = f"https://github.com/{FORK_REPO}"
UPSTREAM_REPO = "ok-oldking/ok-wuthering-waves"
UPSTREAM_REPO_URL = f"https://github.com/{UPSTREAM_REPO}"

# Entire directories strictly owned by the downstream fork; every file under these
# directories is forced to match HEAD ('ours') and any upstream-added files under
# them are removed so upstream cannot inject workflows and GITHUB_TOKEN pushes never
# hit GitHub's `.github/workflows/*` App permission restriction.
FORK_OWNED_DIRS: tuple[str, ...] = (
    ".github/workflows",
)

# Files strictly owned by the downstream fork; always resolved to HEAD ('ours')
# during upstream merges even on modify/delete or add/add conflicts.
FORK_OWNED_FILES: tuple[str, ...] = (
    "pyappify.yml",
    "deploy.txt",
    ".gitattributes",
    "AGENTS.md",
    "run_tests.ps1",
    "icons/icon.png",
    "icons/icon.ico",
    ".github/workflows/build.yml",
    ".github/workflows/test.yml",
    ".github/workflows/sync-upstream.yml",
    ".github/workflows/mirrorchyan_uploading.yml",
    ".github/workflows/mirrorchyan_release_note.yml",
    ".github/workflows/sign_exe.yml",
    ".github/workflows/close_stale_issues.yml",
    ".github/workflows/sync_issue_labels.yml",
    ".github/workflows/docs.yml",
    ".github/workflows/pull-request-review.lock.yml",
    ".github/workflows/pull-request-review.md",
    ".github/workflows/issue-triage.lock.yml",
    ".github/workflows/issue-triage.md",
    ".github/scripts/generate_release_notes.py",
    ".github/scripts/apply_build_disguise.py",
    ".github/scripts/prepare_packaging_tree.py",
    ".github/scripts/sync_upstream_ci.py",
    ".github/scripts/verify_fork_invariants.py",
    "tests/test_generate_release_notes.py",
    "tests/TestUpstreamSync.py",
    "tests/TestDisguise.py",
    "fork/run_tests_safe.py",
    "fork/sync_upstream.ps1",
)

# Mirrors pyappify/versions.py tag parsing so tag discovery also works on bare
# CI Python before pip dependencies are installed.
_VERSION_TAG_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_.-]*?[-_/])??([vV])?(\d+(?:\.\d+){0,3})"
    r"(?:[-._]?([A-Za-z]+)(?:[-._]?(\d+))?)?$"
)
_UPSTREAM_TAG_RE = re.compile(
    r"^v(\d+)\.(\d+)\.(\d+)(?:[-._]?([A-Za-z]+)(?:[-._]?(\d+))?)?$"
)
_FORK_FOUR_PART_RE = re.compile(
    r"^v(\d+)\.(\d+)\.(\d+)\.(\d+)(?:[-._]?([A-Za-z]+)(?:[-._]?(\d+))?)?$"
)
_CHANGELOG_HEADING_DATE_RE = re.compile(r"\((\d{4}-\d{2}-\d{2})\)")

_OTHER_RANK = 3
_RELEASE_RANK = 5
_WORD_RANK = {
    "dev": 0,
    "alpha": 1,
    "a": 1,
    "beta": 2,
    "b": 2,
    "rc": 4,
    "c": 4,
    "pre": 4,
    "preview": 4,
    "post": 6,
}


def _parse_version_tag(tag_name: str):
    match = _VERSION_TAG_RE.match(tag_name or "")
    if not match:
        return None
    _prefix, v, numbers, word, number = match.groups()
    parts = [int(part) for part in numbers.split(".")]
    if len(parts) == 1 and not v:
        return None
    return match, parts, (word or "").lower(), number


def version_tag_key(tag_name: str) -> tuple | None:
    """Sort key identical to pyappify.versions.version_tag_key."""
    parsed = _parse_version_tag(tag_name)
    if parsed is None:
        return None
    _match, parts, word, number = parsed
    padded = parts + [0] * (4 - len(parts))
    rank = _WORD_RANK.get(word, _OTHER_RANK) if word else _RELEASE_RANK
    number_key = -1 if number is None else int(number)
    return tuple(padded) + (rank, number_key, word if rank == _OTHER_RANK else "")


def is_release_version_tag(tag_name: str) -> bool:
    key = version_tag_key(tag_name)
    return key is not None and key[4] >= _RELEASE_RANK


def is_greater_numeric_version(version1: str, version2: str) -> bool:
    """Identical to pyappify.versions.is_greater_version (strict dot-integer comparison)."""
    try:
        v1_parts = [int(p) for p in version1.lstrip("vV").split(".")]
        v2_parts = [int(p) for p in version2.lstrip("vV").split(".")]
        return v1_parts > v2_parts
    except (ValueError, AttributeError):
        return False


def sort_version_tags(tag_names: Iterable[str]) -> list[str]:
    keyed = [(version_tag_key(name), name) for name in tag_names]
    valid = sorted((item for item in keyed if item[0] is not None), key=lambda item: item[1])
    return [name for _key, name in sorted(valid, key=lambda item: item[0], reverse=True)]


def select_target_upstream_tag(
    upstream_tags: Iterable[str],
    include_prerelease: bool = False,
) -> str | None:
    """Pick the newest upstream 3-part tag (excluding 4-part fork tags)."""
    candidates: list[str] = []
    for raw in upstream_tags:
        tag = raw.strip()
        if not tag or _FORK_FOUR_PART_RE.match(tag):
            continue
        if not _UPSTREAM_TAG_RE.match(tag):
            continue
        if not include_prerelease and not is_release_version_tag(tag):
            continue
        candidates.append(tag)
    ordered = sort_version_tags(set(candidates))
    return ordered[0] if ordered else None


def has_fork_release_tag(base_tag: str, existing_tags: Iterable[str]) -> bool:
    """Return True if a 4-part fork release tag matching ``base_tag`` already exists."""
    cleaned = base_tag.strip()
    if not cleaned:
        return False

    four_base = _FORK_FOUR_PART_RE.match(cleaned)
    if four_base:
        base_key = version_tag_key(cleaned)
        if base_key is None:
            return cleaned in {t.strip() for t in existing_tags}
        target_triplet = (int(four_base.group(1)), int(four_base.group(2)), int(four_base.group(3)))
        for raw in existing_tags:
            tag = raw.strip()
            m = _FORK_FOUR_PART_RE.match(tag)
            if not m:
                continue
            if (int(m.group(1)), int(m.group(2)), int(m.group(3))) != target_triplet:
                continue
            cand_key = version_tag_key(tag)
            if cand_key is not None and cand_key >= base_key:
                return True
        return False

    match = _UPSTREAM_TAG_RE.match(cleaned)
    if not match:
        return False

    target_triplet = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    base_is_release = is_release_version_tag(cleaned)
    base_key = version_tag_key(cleaned)
    base_stage = base_key[4:] if base_key is not None else (_RELEASE_RANK, -1, "")

    for raw in existing_tags:
        tag = raw.strip()
        m = _FORK_FOUR_PART_RE.match(tag)
        if not m:
            continue
        if (int(m.group(1)), int(m.group(2)), int(m.group(3))) != target_triplet:
            continue
        if base_is_release:
            if is_release_version_tag(tag):
                return True
        else:
            cand_key = version_tag_key(tag)
            if cand_key is not None and cand_key[4:] >= base_stage:
                return True
    return False


def compute_next_fork_tag(upstream_tag: str, existing_tags: Iterable[str]) -> str:
    """Compute the next 4-part fork release tag v<MAJOR>.<MINOR>.<PATCH>.<N>.

    Verifies ordering against both built-in numeric comparison and
    pyappify.versions (when installed).
    """
    cleaned = upstream_tag.strip()
    match = _UPSTREAM_TAG_RE.match(cleaned)
    if not match:
        four = _FORK_FOUR_PART_RE.match(cleaned)
        if not four:
            raise ValueError(
                f"Expected 3-part upstream tag like 'v3.8.31', got {upstream_tag!r}"
            )
        major, minor, patch = int(four.group(1)), int(four.group(2)), int(four.group(3))
        pre_word, pre_num = four.group(5), four.group(6)
    else:
        major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
        pre_word, pre_num = match.group(4), match.group(5)

    suffix = ""
    if pre_word:
        suffix = f"-{pre_word}" + (f".{pre_num}" if pre_num is not None else "")

    max_rev = 0
    existing_same_base: list[str] = []
    for raw in existing_tags:
        tag = raw.strip()
        m = _FORK_FOUR_PART_RE.match(tag)
        if not m:
            continue
        if (int(m.group(1)), int(m.group(2)), int(m.group(3))) == (major, minor, patch):
            rev = int(m.group(4))
            if rev > max_rev:
                max_rev = rev
            existing_same_base.append(tag)

    next_rev = max_rev + 1
    candidate = f"v{major}.{minor}.{patch}.{next_rev}{suffix}"
    base_three_part = f"v{major}.{minor}.{patch}"

    if not suffix:
        if not is_greater_numeric_version(candidate, base_three_part):
            raise RuntimeError(f"Computed tag {candidate} is not greater than {base_three_part}")
        for prev in existing_same_base:
            if not prev.split("-")[0] or "-" in prev:
                continue
            if not is_greater_numeric_version(candidate, prev):
                raise RuntimeError(f"Computed tag {candidate} is not greater than existing {prev}")

    try:
        from pyappify import versions as pv  # type: ignore
    except ImportError:
        pv = None

    if pv is not None:
        if not pv.is_version_tag(candidate):
            raise RuntimeError(f"pyappify.versions rejected {candidate} as a version tag")
        if not suffix:
            if not pv.is_release_version(candidate):
                raise RuntimeError(f"pyappify.versions rejected {candidate} as a release tag")
            if not pv.is_greater_version(candidate, base_three_part):
                raise RuntimeError(
                    f"pyappify.versions.is_greater_version({candidate!r}, {base_three_part!r}) is False"
                )
        cand_key = pv.version_tag_key(candidate)
        orig_key = pv.version_tag_key(cleaned)
        if cand_key is None or orig_key is None or not (cand_key > orig_key):
            raise RuntimeError(
                f"pyappify.versions.version_tag_key({candidate!r}) <= {cleaned!r}"
            )

    return candidate


def _run_git(
    repo_dir: Path,
    args: Sequence[str],
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    for attempt in range(8):
        result = subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0 and "index.lock" in (result.stderr or "") and attempt < 7:
            time.sleep(0.15 * (attempt + 1))
            continue
        break
    if check and result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed (exit {result.returncode}): {result.stderr.strip()}"
        )
    return result


def list_remote_tags(repo_dir: Path, remote: str = "upstream") -> list[str]:
    """List v* tag names from a remote (or local repo fallback if remote does not exist)."""
    res = _run_git(repo_dir, ["ls-remote", "--tags", "--refs", remote], check=False)
    if res.returncode == 0 and res.stdout.strip():
        tags: list[str] = []
        for line in res.stdout.splitlines():
            parts = line.strip().split()
            if len(parts) == 2 and parts[1].startswith("refs/tags/"):
                tag = parts[1][len("refs/tags/"):]
                if tag.startswith("v"):
                    tags.append(tag)
        return tags

    local = _run_git(repo_dir, ["tag", "-l", "v*"], check=True)
    return [line.strip() for line in local.stdout.splitlines() if line.strip()]


def list_local_tags(repo_dir: Path) -> list[str]:
    res = _run_git(repo_dir, ["tag", "-l", "v*"], check=True)
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def is_git_ancestor(repo_dir: Path, ancestor_ref: str, descendant_ref: str = "HEAD") -> bool:
    res = _run_git(
        repo_dir,
        ["merge-base", "--is-ancestor", ancestor_ref, descendant_ref],
        check=False,
    )
    if res.returncode == 0:
        return True
    if res.returncode == 1:
        return False
    raise RuntimeError(
        f"git merge-base --is-ancestor {ancestor_ref} {descendant_ref} failed: {res.stderr.strip()}"
    )


def resolve_base_tag_for_ref(repo_dir: Path, target_ref: str) -> str:
    """Determine the 3-part vX.Y.Z base tag for a tag or commit/branch ref."""
    cleaned = target_ref.strip()
    if _UPSTREAM_TAG_RE.match(cleaned) or _FORK_FOUR_PART_RE.match(cleaned):
        return cleaned
    desc = _run_git(
        repo_dir,
        ["describe", "--tags", "--abbrev=0", "--match", "v[0-9]*.[0-9]*.[0-9]*", cleaned],
        check=False,
    )
    if desc.returncode == 0 and desc.stdout.strip():
        tag = desc.stdout.strip()
        four = _FORK_FOUR_PART_RE.match(tag)
        if four:
            return f"v{four.group(1)}.{four.group(2)}.{four.group(3)}"
        return tag
    raise RuntimeError(f"Could not determine upstream vX.Y.Z base tag for ref {target_ref!r}")


def discover_upstream_target(
    repo_dir: Path,
    remote: str = "upstream",
    upstream_ref: str = "",
    include_prerelease: bool = False,
    force_release: bool = False,
    head_ref: str = "HEAD",
) -> dict[str, object]:
    """Discover the target upstream ref/tag and determine whether a sync is needed."""
    explicit_ref = upstream_ref.strip()
    if explicit_ref:
        commit = _run_git(repo_dir, ["rev-parse", "--verify", f"{explicit_ref}^{{commit}}"]).stdout.strip()
        base_tag = resolve_base_tag_for_ref(repo_dir, explicit_ref)
        target_ref = explicit_ref
    else:
        remote_tags = list_remote_tags(repo_dir, remote=remote)
        selected = select_target_upstream_tag(remote_tags, include_prerelease=include_prerelease)
        if not selected:
            return {
                "found": False,
                "target_ref": "",
                "base_tag": "",
                "target_commit": "",
                "already_merged": True,
                "already_released": True,
                "needs_sync": False,
                "next_fork_tag": "",
            }
        commit = _run_git(repo_dir, ["rev-parse", "--verify", f"{selected}^{{commit}}"]).stdout.strip()
        base_tag = selected
        target_ref = selected

    already_merged = is_git_ancestor(repo_dir, commit, head_ref)
    local_tags = list_local_tags(repo_dir)
    already_released = has_fork_release_tag(base_tag, local_tags) if base_tag else True
    needs_sync = (not already_merged) or (not already_released) or bool(force_release)
    next_fork_tag = compute_next_fork_tag(base_tag, local_tags) if base_tag else ""

    return {
        "found": True,
        "target_ref": target_ref,
        "base_tag": base_tag,
        "target_commit": commit,
        "already_merged": already_merged,
        "already_released": already_released,
        "needs_sync": needs_sync,
        "next_fork_tag": next_fork_tag,
    }


def list_unmerged_files(repo_dir: Path) -> list[str]:
    res = _run_git(repo_dir, ["diff", "--name-only", "--diff-filter=U"], check=True)
    return sorted({line.strip() for line in res.stdout.splitlines() if line.strip()})


def ensure_fork_package_metadata_text(
    pyproject_text: str | None = None,
    setup_py_text: str | None = None,
    slug: str = APP_SLUG,
    repo_url: str = FORK_REPO_URL,
) -> tuple[str | None, str | None]:
    """Re-ensure name = 'lunar-helper' and downstream repo URLs in pyproject.toml & setup.py."""
    new_pyproject = pyproject_text
    if new_pyproject is not None:
        new_pyproject = re.sub(
            r'(?m)^(\s*name\s*=\s*)"[^"]+"',
            rf'\1"{slug}"',
            new_pyproject,
            count=1,
        )
        new_pyproject = new_pyproject.replace(
            "https://github.com/ok-oldking/ok-wuthering-waves",
            repo_url,
        ).replace(
            "https://github.com/ok-oldking/ok-script",
            repo_url,
        )

    new_setup = setup_py_text
    if new_setup is not None:
        new_setup = re.sub(
            r'(\bname\s*=\s*)["\'][^"\']+["\']',
            rf'\1"{slug}"',
            new_setup,
            count=1,
        )
        new_setup = re.sub(
            r'(\burl\s*=\s*)["\'][^"\']+["\']',
            rf'\1"{repo_url}"',
            new_setup,
            count=1,
        )

    return new_pyproject, new_setup


def ensure_fork_package_metadata(
    repo_dir: Path,
    slug: str = APP_SLUG,
    repo_url: str = FORK_REPO_URL,
    stage: bool = False,
) -> list[str]:
    """Ensure pyproject.toml and setup.py retain fork slug and URLs on disk."""
    updated: list[str] = []
    pyproject_path = repo_dir / "pyproject.toml"
    setup_path = repo_dir / "setup.py"

    if pyproject_path.is_file():
        orig = pyproject_path.read_text(encoding="utf-8")
        patched, _ = ensure_fork_package_metadata_text(pyproject_text=orig, slug=slug, repo_url=repo_url)
        if patched is not None and patched != orig:
            pyproject_path.write_text(patched, encoding="utf-8", newline="\n")
            updated.append("pyproject.toml")

    if setup_path.is_file():
        orig = setup_path.read_text(encoding="utf-8")
        _, patched = ensure_fork_package_metadata_text(setup_py_text=orig, slug=slug, repo_url=repo_url)
        if patched is not None and patched != orig:
            setup_path.write_text(patched, encoding="utf-8", newline="\n")
            updated.append("setup.py")

    if stage and updated:
        _run_git(repo_dir, ["add", "--", *updated], check=True)
    return updated


def _entry_key(entry) -> tuple[str | None, str]:
    return (entry.msgctxt, entry.msgid)


def _has_translation(entry) -> bool:
    if entry.msgstr and entry.msgstr.strip():
        return True
    if entry.msgstr_plural and any(v and v.strip() for v in entry.msgstr_plural.values()):
        return True
    return False


def _clone_po_entry(polib_mod, src):
    cloned = polib_mod.POEntry(
        msgid=src.msgid,
        msgstr=src.msgstr,
        msgid_plural=src.msgid_plural,
        msgstr_plural=dict(src.msgstr_plural) if src.msgstr_plural else {},
        msgctxt=src.msgctxt,
        obsolete=src.obsolete,
        encoding=src.encoding,
    )
    cloned.comment = src.comment
    cloned.tcomment = src.tcomment
    cloned.occurrences = list(src.occurrences)
    cloned.flags = list(src.flags)
    return cloned


def merge_po_catalogs(
    ours_po_text: str,
    theirs_po_text: str,
    base_po_text: str | None = None,
):
    """3-way (or 2-way) merge two gettext .po catalogs into a deterministic polib.POFile."""
    import polib

    ours = polib.pofile(ours_po_text)
    theirs = polib.pofile(theirs_po_text)
    base = polib.pofile(base_po_text) if base_po_text else None

    base_map = {_entry_key(e): e for e in base} if base is not None else {}
    ours_map = {_entry_key(e): e for e in ours}
    theirs_map = {_entry_key(e): e for e in theirs}

    merged = polib.POFile(wrapwidth=theirs.wrapwidth or ours.wrapwidth or 78)
    merged.header = theirs.header or ours.header
    merged.metadata = dict(ours.metadata)
    merged.metadata.update(theirs.metadata)
    merged.metadata_is_fuzzy = theirs.metadata_is_fuzzy

    for t_entry in theirs:
        key = _entry_key(t_entry)
        entry = _clone_po_entry(polib, t_entry)
        o_entry = ours_map.get(key)
        b_entry = base_map.get(key)
        if o_entry is not None:
            # Prefer fork's translation if upstream is untranslated/fuzzy while fork translated it,
            # or if fork intentionally customized msgstr relative to base while upstream did not.
            ours_translated = _has_translation(o_entry) and "fuzzy" not in o_entry.flags
            theirs_translated = _has_translation(t_entry) and "fuzzy" not in t_entry.flags
            ours_changed_from_base = (
                b_entry is not None
                and (o_entry.msgstr != b_entry.msgstr or o_entry.msgstr_plural != b_entry.msgstr_plural)
            )
            theirs_changed_from_base = (
                b_entry is not None
                and (t_entry.msgstr != b_entry.msgstr or t_entry.msgstr_plural != b_entry.msgstr_plural)
            )
            if (ours_translated and not theirs_translated) or (
                ours_changed_from_base and not theirs_changed_from_base and _has_translation(o_entry)
            ):
                entry.msgstr = o_entry.msgstr
                if o_entry.msgstr_plural:
                    entry.msgstr_plural = dict(o_entry.msgstr_plural)
                entry.flags = [f for f in entry.flags if f != "fuzzy"]
        merged.append(entry)

    # Preserve fork-only entries that do not exist in upstream (e.g. custom tab strings).
    for o_entry in ours:
        if o_entry.obsolete:
            continue
        key = _entry_key(o_entry)
        if key in theirs_map:
            continue
        b_entry = base_map.get(key)
        if b_entry is None:
            # Added on fork side
            merged.append(_clone_po_entry(polib, o_entry))
        elif o_entry.msgstr != b_entry.msgstr and _has_translation(o_entry):
            # Modified on fork side even though upstream removed it
            merged.append(_clone_po_entry(polib, o_entry))

    return merged


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically replace binary file via temp sibling (avoids Windows ERROR_USER_MAPPED_FILE / Errno 22)."""
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp_path.write_bytes(data)
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def compile_po_to_mo_bytes(po_file_or_text) -> bytes:
    """Deterministically compile a polib.POFile or .po text into binary .mo bytes."""
    import polib

    po = polib.pofile(po_file_or_text) if isinstance(po_file_or_text, str) else po_file_or_text
    return po.to_binary()


def _git_stage_blob(repo_dir: Path, stage: int, rel_path: str) -> str | None:
    res = _run_git(repo_dir, ["show", f":{stage}:{rel_path}"], check=False)
    return res.stdout if res.returncode == 0 else None


def _git_head_exists(repo_dir: Path, rel_path: str) -> bool:
    return _run_git(repo_dir, ["cat-file", "-e", f"HEAD:{rel_path}"], check=False).returncode == 0


def _restore_fork_owned_dir(repo_dir: Path, rel_dir: str) -> list[str]:
    """Force an entire directory (e.g. ``.github/workflows``) to match ``HEAD`` byte-for-byte.

    Restores every ``HEAD``-tracked file under ``rel_dir`` and removes any new file
    introduced by upstream under ``rel_dir`` so upstream never injects active workflows
    and ``GITHUB_TOKEN`` pushes never touch ``.github/workflows/*``.
    """
    restored: list[str] = []
    head_ls = _run_git(
        repo_dir,
        ["ls-tree", "-r", "-z", "--name-only", "HEAD", "--", rel_dir],
        check=False,
    )
    head_paths = {
        p.replace("\\", "/")
        for p in head_ls.stdout.split("\0")
        if p.strip()
    }

    idx_ls = _run_git(
        repo_dir,
        ["ls-files", "-z", "--", rel_dir],
        check=False,
    )
    idx_paths = {
        p.replace("\\", "/")
        for p in idx_ls.stdout.split("\0")
        if p.strip()
    }

    disk_paths: set[str] = set()
    target_dir = repo_dir / rel_dir
    if target_dir.exists():
        for child in target_dir.rglob("*"):
            if child.is_file() or child.is_symlink():
                disk_paths.add(child.relative_to(repo_dir).as_posix())

    extras = sorted((idx_paths | disk_paths) - head_paths)
    if extras:
        _run_git(repo_dir, ["rm", "-f", "--ignore-unmatch", "--", *extras], check=True)
        for extra in extras:
            extra_file = repo_dir / extra
            if extra_file.is_file() or extra_file.is_symlink():
                extra_file.unlink()
            restored.append(extra)

    sorted_head = sorted(head_paths)
    if sorted_head:
        _run_git(repo_dir, ["checkout", "HEAD", "--", *sorted_head], check=True)
        _run_git(repo_dir, ["add", "--", *sorted_head], check=True)
        restored.extend(sorted_head)

    return restored


def auto_resolve_merge_tree(repo_dir: Path) -> dict[str, object]:
    """Auto-resolve fork-owned files, package metadata, and i18n .po/.mo files during a git merge."""
    resolved_files: list[str] = []

    # 1. Restore entire fork-owned directories (e.g. .github/workflows) and individual files to HEAD.
    for rel_dir in FORK_OWNED_DIRS:
        resolved_files.extend(_restore_fork_owned_dir(repo_dir, rel_dir))

    existing_owned = [rel_path for rel_path in FORK_OWNED_FILES if _git_head_exists(repo_dir, rel_path)]
    if existing_owned:
        _run_git(repo_dir, ["checkout", "HEAD", "--", *existing_owned], check=True)
        _run_git(repo_dir, ["add", "--", *existing_owned], check=True)
        resolved_files.extend(existing_owned)

    unmerged = set(list_unmerged_files(repo_dir))

    # 2. If pyproject.toml, setup.py, or requirements.txt conflicted, take upstream's
    # dependency updates ('--theirs') and then re-apply fork package metadata.
    for dep_file in ("requirements.txt", "pyproject.toml", "setup.py"):
        if dep_file in unmerged:
            theirs_blob = _git_stage_blob(repo_dir, 3, dep_file)
            if theirs_blob is not None:
                (repo_dir / dep_file).write_text(theirs_blob, encoding="utf-8", newline="\n")
                _run_git(repo_dir, ["add", "--", dep_file], check=True)
                resolved_files.append(dep_file)

    meta_updated = ensure_fork_package_metadata(repo_dir, stage=True)
    for item in meta_updated:
        if item not in resolved_files:
            resolved_files.append(item)

    # 3. Auto-merge i18n/*/LC_MESSAGES/ok.po and deterministically recompile ok.mo via polib.
    unmerged = set(list_unmerged_files(repo_dir))
    i18n_root = repo_dir / "i18n"
    if i18n_root.is_dir():
        import polib

        for po_path in sorted(i18n_root.glob("*/LC_MESSAGES/ok.po")):
            rel_po = po_path.relative_to(repo_dir).as_posix()
            mo_path = po_path.with_suffix(".mo")
            rel_mo = mo_path.relative_to(repo_dir).as_posix()

            if rel_po in unmerged:
                base_po = _git_stage_blob(repo_dir, 1, rel_po)
                ours_po = _git_stage_blob(repo_dir, 2, rel_po)
                theirs_po = _git_stage_blob(repo_dir, 3, rel_po)
                if ours_po is not None and theirs_po is not None:
                    merged_po = merge_po_catalogs(ours_po, theirs_po, base_po_text=base_po)
                    po_text = str(merged_po)
                    po_path.write_text(po_text, encoding="utf-8", newline="\n")
                    _atomic_write_bytes(mo_path, merged_po.to_binary())
                    _run_git(repo_dir, ["add", "--", rel_po, rel_mo], check=True)
                    resolved_files.extend([rel_po, rel_mo])
                    continue

            # Even when ok.po merged cleanly via git text merge, recompile ok.mo
            # so binary .mo conflicts are always resolved deterministically.
            po_content = po_path.read_text(encoding="utf-8")
            if "<<<<<<<" not in po_content:
                parsed_po = polib.pofile(po_content)
                _atomic_write_bytes(mo_path, parsed_po.to_binary())
                _run_git(repo_dir, ["add", "--", rel_po, rel_mo], check=True)
                if rel_mo in unmerged and rel_mo not in resolved_files:
                    resolved_files.append(rel_mo)

    # 4. Auto-merge root CHANGELOG*.md add/add conflicts (preserving new upstream release
    # sections at top and retaining 4-part fork release sections above their 3-part base).
    unmerged = set(list_unmerged_files(repo_dir))
    for rel_chg in sorted(unmerged):
        p_chg = Path(rel_chg)
        if p_chg.parent == Path(".") and p_chg.name.startswith("CHANGELOG") and p_chg.name.endswith(".md"):
            base_chg = _git_stage_blob(repo_dir, 1, rel_chg)
            ours_chg = _git_stage_blob(repo_dir, 2, rel_chg)
            theirs_chg = _git_stage_blob(repo_dir, 3, rel_chg)
            if ours_chg is not None and theirs_chg is not None:
                merged_chg = merge_changelog_text(ours_chg, theirs_chg, base_text=base_chg)
                (repo_dir / rel_chg).write_text(merged_chg, encoding="utf-8", newline="\n")
                _run_git(repo_dir, ["add", "--", rel_chg], check=True)
                resolved_files.append(rel_chg)

    remaining = list_unmerged_files(repo_dir)
    return {
        "resolved_files": sorted(set(resolved_files)),
        "unresolved_files": remaining,
        "clean": len(remaining) == 0,
    }


def _normalize_ver(token: str) -> str:
    cleaned = token.strip().strip("[]")
    return cleaned[1:] if cleaned.startswith(("v", "V")) else cleaned


def _parse_changelog_sections(changelog_text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a CHANGELOG*.md file into ``(preamble, [(normalized_version, raw_section_block), ...])``."""
    lines = changelog_text.splitlines()
    first_heading_idx = next((i for i, line in enumerate(lines) if line.startswith("## ")), None)
    if first_heading_idx is None:
        return changelog_text.strip(), []

    preamble = "\n".join(lines[:first_heading_idx]).strip()
    sections: list[tuple[str, str]] = []
    cur_ver = ""
    cur_lines: list[str] = []

    for line in lines[first_heading_idx:]:
        if line.startswith("## "):
            if cur_lines:
                sections.append((cur_ver, "\n".join(cur_lines).strip()))
            rest = line[3:].strip()
            token = rest.split(maxsplit=1)[0] if rest else ""
            cur_ver = _normalize_ver(token)
            cur_lines = [line]
        else:
            cur_lines.append(line)

    if cur_lines:
        sections.append((cur_ver, "\n".join(cur_lines).strip()))
    return preamble, sections


def merge_changelog_text(
    ours_text: str,
    theirs_text: str,
    base_text: str | None = None,
) -> str:
    """Merge ``ours`` and ``theirs`` CHANGELOG*.md texts in descending version order.

    Keeps all upstream (``theirs``) sections intact and slots any fork-only sections
    (such as 4-part ``## vX.Y.Z.N`` entries) right above the first older section.
    """
    ours_preamble, ours_sections = _parse_changelog_sections(ours_text)
    theirs_preamble, theirs_sections = _parse_changelog_sections(theirs_text)
    _, base_sections = _parse_changelog_sections(base_text) if base_text else ("", [])

    theirs_vers = {ver for ver, _ in theirs_sections if ver}
    base_vers = {ver for ver, _ in base_sections if ver}

    fork_extra_sections: list[tuple[str, str]] = []
    for ver, block in ours_sections:
        if not ver or ver in theirs_vers:
            continue
        if ver not in base_vers or _FORK_FOUR_PART_RE.match(f"v{ver}") is not None:
            fork_extra_sections.append((ver, block))

    merged_sections: list[tuple[str, str]] = list(theirs_sections)
    # Insert from oldest to newest so multiple fork entries for the same base keep descending order.
    for ver, block in reversed(fork_extra_sections):
        cand_key = version_tag_key(f"v{ver}")
        if cand_key is None:
            merged_sections.insert(0, (ver, block))
            continue
        insert_at = len(merged_sections)
        for idx, (existing_ver, _) in enumerate(merged_sections):
            existing_key = version_tag_key(f"v{existing_ver}") if existing_ver else None
            if existing_key is not None and cand_key > existing_key:
                insert_at = idx
                break
        merged_sections.insert(insert_at, (ver, block))

    preamble = theirs_preamble or ours_preamble
    blocks = ([preamble] if preamble else []) + [block for _, block in merged_sections if block]
    return "\n\n".join(blocks) + "\n" if blocks else ""


def extract_changelog_section_with_date(
    changelog_text: str,
    tag: str,
) -> tuple[str | None, str | None]:
    """Return (body, YYYY-MM-DD_or_None) for ``tag`` in ``changelog_text``."""
    target = _normalize_ver(tag)
    if not target:
        return None, None

    lines = changelog_text.splitlines()
    capturing = False
    found_date: str | None = None
    captured: list[str] = []

    for line in lines:
        if line.startswith("## "):
            if capturing:
                break
            rest = line[3:].strip()
            if not rest:
                continue
            token = rest.split(maxsplit=1)[0]
            if _normalize_ver(token) == target:
                capturing = True
                date_match = _CHANGELOG_HEADING_DATE_RE.search(rest)
                if date_match:
                    found_date = date_match.group(1)
            continue
        if capturing:
            if line.startswith("# "):
                break
            captured.append(line)

    if not capturing:
        return None, None
    body = "\n".join(captured).strip()
    return (body or None), found_date


def clone_changelog_section_text(
    changelog_text: str,
    upstream_tag: str,
    fork_tag: str,
    release_date: str | None = None,
    fallback_body: str | None = None,
) -> str:
    """Prepend ``## <fork_tag> (<date>)`` cloned from ``upstream_tag`` before the first ``## `` heading."""
    existing_body, _ = extract_changelog_section_with_date(changelog_text, fork_tag)
    if existing_body is not None:
        return changelog_text

    body, upstream_date = extract_changelog_section_with_date(changelog_text, upstream_tag)
    if not body:
        body = (fallback_body or f"- Synced upstream release {upstream_tag}.").strip()

    date_str = release_date or upstream_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    tag_heading = fork_tag if fork_tag.startswith("v") else f"v{fork_tag}"
    new_block = f"## {tag_heading} ({date_str})\n{body}"

    lines = changelog_text.splitlines()
    insert_idx = next((i for i, line in enumerate(lines) if line.startswith("## ")), None)
    if insert_idx is None:
        base = changelog_text.rstrip()
        return f"{base}\n\n{new_block}\n" if base else f"# Changelog\n\n{new_block}\n"

    before = "\n".join(lines[:insert_idx]).rstrip()
    after = "\n".join(lines[insert_idx:])
    prefix = f"{before}\n\n" if before else ""
    return f"{prefix}{new_block}\n\n{after}\n"


def clone_changelogs_in_repo(
    repo_dir: Path,
    upstream_tag: str,
    fork_tag: str,
    release_date: str | None = None,
) -> list[str]:
    """Clone ``upstream_tag`` notes under ``## <fork_tag>`` across all root CHANGELOG*.md files."""
    en_path = repo_dir / "CHANGELOG.md"
    en_fallback: str | None = None
    if en_path.is_file():
        en_fallback, _ = extract_changelog_section_with_date(
            en_path.read_text(encoding="utf-8"),
            upstream_tag,
        )

    modified: list[str] = []
    for path in sorted(repo_dir.glob("CHANGELOG*.md")):
        if not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        updated = clone_changelog_section_text(
            original,
            upstream_tag=upstream_tag,
            fork_tag=fork_tag,
            release_date=release_date,
            fallback_body=en_fallback,
        )
        if updated != original:
            path.write_text(updated, encoding="utf-8", newline="\n")
            modified.append(path.name)
    return modified


def build_diagnostic_report(
    *,
    kind: str,
    upstream_ref: str,
    diagnostic_branch: str,
    target_branch: str = "master",
    unresolved_files: Sequence[str] = (),
    resolved_files: Sequence[str] = (),
    details: str = "",
    run_url: str = "",
    max_chars: int = 58000,
) -> str:
    """Build a structured Markdown summary for automated conflict/check-failure PRs and Issues."""
    titles = {
        "conflict": f"Upstream sync merge conflicts for `{upstream_ref}`",
        "invariant_failure": f"Fork invariant verification failed after merging `{upstream_ref}`",
        "test_failure": f"Unit test suite failed after merging `{upstream_ref}`",
    }
    heading = titles.get(kind, f"Upstream sync stopped for `{upstream_ref}`")

    lines: list[str] = [
        f"## {heading}",
        "",
        "> **Safety guard triggered:** The default branch and releases were **not** modified.",
        "",
        f"- **Upstream target:** `{upstream_ref}` ([upstream release/tag]({UPSTREAM_REPO_URL}/tree/{upstream_ref}))",
        f"- **Target fork branch:** `{target_branch}`",
        f"- **Diagnostic branch:** `{diagnostic_branch}`",
    ]
    if run_url:
        lines.append(f"- **Workflow run:** {run_url}")

    if unresolved_files:
        lines.append("")
        lines.append(f"### Unresolved Conflicted Files ({len(unresolved_files)})")
        lines.append("")
        for f in unresolved_files:
            lines.append(f"- `{f}`")

    if resolved_files:
        lines.append("")
        lines.append(f"### Auto-Resolved Files ({len(resolved_files)})")
        lines.append("")
        for f in resolved_files[:40]:
            lines.append(f"- `{f}`")
        if len(resolved_files) > 40:
            lines.append(f"- _(and {len(resolved_files) - 40} more)_")

    if details and details.strip():
        snippet = details.strip()
        budget = max(2000, max_chars - len("\n".join(lines)) - 1200)
        if len(snippet) > budget:
            snippet = snippet[-budget:]
            snippet = "... (truncated) ...\n" + snippet
        lines.extend([
            "",
            "### Diagnostic Output",
            "",
            "```text",
            snippet,
            "```",
        ])

    lines.extend([
        "",
        "### How to Resolve Locally",
        "",
        "```powershell",
        f".\\fork\\sync_upstream.ps1 {upstream_ref}",
        "$env:__COMPAT_LAYER = 'RunAsInvoker'",
        ".\\.venv\\Scripts\\python.exe .github/scripts/verify_fork_invariants.py",
        ".\\.venv\\Scripts\\python.exe fork/run_tests_safe.py",
        "```",
    ])

    return "\n".join(lines) + "\n"


def _write_github_output(output_path: str, data: dict[str, object]) -> None:
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as handle:
        for key, value in data.items():
            if isinstance(value, bool):
                rendered = "true" if value else "false"
            elif isinstance(value, (list, dict)):
                rendered = json.dumps(value)
            else:
                rendered = str(value)
            if "\n" in rendered:
                delim = "EOF_SYNC_UPSTREAM"
                handle.write(f"{key}<<{delim}\n{rendered}\n{delim}\n")
            else:
                handle.write(f"{key}={rendered}\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Automated upstream sync helper.")
    parser.add_argument("--repo-dir", default=".", help="Git repository root directory")
    parser.add_argument(
        "--github-output",
        default=os.environ.get("GITHUB_OUTPUT", ""),
        help="Optional GITHUB_OUTPUT file path",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_disc = sub.add_parser("discover", help="Discover target upstream tag and next 4-part fork tag")
    p_disc.add_argument("--remote", default="upstream")
    p_disc.add_argument("--upstream-ref", default="")
    p_disc.add_argument("--include-prerelease", action="store_true")
    p_disc.add_argument("--force-release", action="store_true")
    p_disc.add_argument("--head", default="HEAD")

    p_next = sub.add_parser("next-tag", help="Compute next 4-part fork tag for an upstream tag")
    p_next.add_argument("--upstream-tag", required=True)

    sub.add_parser("resolve-merge", help="Auto-resolve fork-owned files, metadata, and i18n .po/.mo")
    sub.add_parser("ensure-metadata", help="Ensure pyproject.toml and setup.py keep fork slug/URLs")

    p_chg = sub.add_parser("clone-changelogs", help="Clone upstream tag section under 4-part fork tag")
    p_chg.add_argument("--upstream-tag", required=True)
    p_chg.add_argument("--fork-tag", required=True)
    p_chg.add_argument("--date", default="")

    p_rep = sub.add_parser("format-report", help="Write a diagnostic Markdown report for PR/Issue")
    p_rep.add_argument("--kind", choices=["conflict", "invariant_failure", "test_failure"], required=True)
    p_rep.add_argument("--upstream-ref", required=True)
    p_rep.add_argument("--diagnostic-branch", required=True)
    p_rep.add_argument("--target-branch", default="master")
    p_rep.add_argument("--details-file", default="")
    p_rep.add_argument("--run-url", default="")
    p_rep.add_argument("--output", required=True)

    args = parser.parse_args(argv)
    repo_dir = Path(args.repo_dir).resolve()

    if args.command == "discover":
        info = discover_upstream_target(
            repo_dir,
            remote=args.remote,
            upstream_ref=args.upstream_ref,
            include_prerelease=args.include_prerelease,
            force_release=args.force_release,
            head_ref=args.head,
        )
        _write_github_output(args.github_output, info)
        print(json.dumps(info, indent=2))
        return 0

    if args.command == "next-tag":
        tag = compute_next_fork_tag(args.upstream_tag, list_local_tags(repo_dir))
        _write_github_output(args.github_output, {"fork_tag": tag})
        print(tag)
        return 0

    if args.command == "resolve-merge":
        result = auto_resolve_merge_tree(repo_dir)
        _write_github_output(
            args.github_output,
            {
                "merge_clean": result["clean"],
                "unresolved_count": len(result["unresolved_files"]),
            },
        )
        print(json.dumps(result, indent=2))
        return 0 if result["clean"] else 2

    if args.command == "ensure-metadata":
        updated = ensure_fork_package_metadata(repo_dir, stage=False)
        print(json.dumps({"updated": updated}, indent=2))
        return 0

    if args.command == "clone-changelogs":
        modified = clone_changelogs_in_repo(
            repo_dir,
            upstream_tag=args.upstream_tag,
            fork_tag=args.fork_tag,
            release_date=args.date.strip() or None,
        )
        _write_github_output(args.github_output, {"modified_changelogs": ",".join(modified)})
        print(json.dumps({"modified": modified}, indent=2))
        return 0

    if args.command == "format-report":
        details = ""
        if args.details_file and Path(args.details_file).is_file():
            details = Path(args.details_file).read_text(encoding="utf-8", errors="replace")
        unresolved = list_unmerged_files(repo_dir) if args.kind == "conflict" else []
        report = build_diagnostic_report(
            kind=args.kind,
            upstream_ref=args.upstream_ref,
            diagnostic_branch=args.diagnostic_branch,
            target_branch=args.target_branch,
            unresolved_files=unresolved,
            details=details,
            run_url=args.run_url,
        )
        Path(args.output).write_text(report, encoding="utf-8", newline="\n")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
