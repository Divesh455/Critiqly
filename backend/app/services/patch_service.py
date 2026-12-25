"""Turn model edits into a validated unified diff. The model never writes files itself."""

import difflib
import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath

from app.core.config import get_settings
from app.core.errors import PatchRejected
from app.rag.scanner import EXCLUDED_DIRS, is_sensitive
from app.schemas.agents import Edit

PROTECTED_NAMES = {
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
    ".gitlab-ci.yml",
    "conftest.py",
    "sitecustomize.py",
    "usercustomize.py",
    "setup.py",
    "pytest.ini",
    "pyproject.toml",
    "ruff.toml",
    "tox.ini",
    "setup.cfg",
    ".gitignore",
}


def safe_target(root: Path, relative: str) -> Path:
    if not relative or "\x00" in relative:
        raise PatchRejected(f"Unsafe path: {relative!r}")
    pure = PurePosixPath(relative.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or ":" in relative or not pure.parts:
        raise PatchRejected(f"Unsafe path: {relative!r}")
    lowered = [p.lower() for p in pure.parts]
    name = lowered[-1]
    if (
        is_sensitive(pure.as_posix())
        or name in PROTECTED_NAMES
        or name.startswith(("dockerfile.", "docker-compose.", "requirements"))
        or name.endswith(".pth")
        or any(p in EXCLUDED_DIRS or p in {".github", ".git"} for p in lowered)
    ):
        raise PatchRejected(f"Protected file: {relative}")
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise PatchRejected(f"Symlinks are not allowed: {relative}")
    if not current.resolve().is_relative_to(root.resolve()):
        raise PatchRejected(f"Path escapes the repository: {relative}")
    return current


def build_patch(root: Path, edits: list[Edit]) -> dict:
    """Return {files: {path: new_text}, originals: {...}, diff, hash}. Writes nothing."""
    settings = get_settings()
    if not edits:
        raise PatchRejected("The model proposed no changes")
    files: dict[str, str] = {}
    originals: dict[str, str | None] = {}
    for edit in edits:
        target = safe_target(root, edit.path)
        relative = target.relative_to(root).as_posix()
        if relative not in originals:
            if target.exists():
                if target.is_dir():
                    raise PatchRejected(f"Path is a directory: {relative}")
                if target.stat().st_size > settings.max_repository_file_bytes:
                    raise PatchRejected(f"File too large to edit: {relative}")
                originals[relative] = target.read_bytes().decode("utf-8")
            else:
                originals[relative] = None
        current = files.get(relative, originals[relative])
        if not edit.search:
            if current is not None:
                raise PatchRejected(f"Empty search on an existing file: {relative}")
            files[relative] = edit.replace
            continue
        if current is None:
            raise PatchRejected(f"File does not exist: {relative}")
        search, replace = edit.search, edit.replace
        if "\r\n" in current and "\r\n" not in search:  # Windows line endings
            search = search.replace("\n", "\r\n")
            replace = replace.replace("\r\n", "\n").replace("\n", "\r\n")
        if current.count(search) != 1:
            raise PatchRejected(
                f"Search text must match exactly once in {relative} "
                f"(matched {current.count(search)} times)"
            )
        files[relative] = current.replace(search, replace, 1)

    if len(files) > settings.max_patch_files:
        raise PatchRejected("Patch changes too many files")
    diff_lines: list[str] = []
    for relative, new in sorted(files.items()):
        old = originals[relative]
        for line in difflib.unified_diff(
            (old or "").splitlines(),
            new.splitlines(),
            "/dev/null" if old is None else f"a/{relative}",
            f"b/{relative}",
            lineterm="",
        ):
            diff_lines.append(line)
    changed = sum(1 for x in diff_lines if x[:1] in "+-" and not x.startswith(("+++ ", "--- ")))
    if changed == 0:
        raise PatchRejected("Patch makes no changes")
    if changed > settings.max_patch_lines:
        raise PatchRejected("Patch changes too many lines")
    digest = hashlib.sha256(json.dumps([files, originals], sort_keys=True).encode()).hexdigest()
    return {
        "files": files,
        "originals": originals,
        "diff": "\n".join(diff_lines) + "\n",
        "hash": digest,
    }


def apply_to_worktree(root: Path, destination: Path, patch: dict) -> None:
    """Copy the repository and apply the patch to the copy. The original is never touched."""
    if destination.exists():
        shutil.rmtree(destination)

    def skip(directory: str, names: list[str]) -> set[str]:
        base = Path(directory)
        return {
            n
            for n in names
            if n.lower() in EXCLUDED_DIRS
            or (base / n).is_symlink()
            or is_sensitive((base / n).relative_to(root).as_posix())
        }

    shutil.copytree(root, destination, ignore=skip)
    for relative, content in patch["files"].items():
        target = safe_target(destination, relative)
        original = patch["originals"][relative]
        source_target = safe_target(root, relative)
        current = source_target.read_bytes().decode() if source_target.exists() else None
        if current != original:
            raise PatchRejected(f"{relative} changed after the patch was proposed")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode())
