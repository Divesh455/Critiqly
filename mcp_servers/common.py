"""Path rules shared by the MCP servers."""

import os
from pathlib import Path, PurePosixPath

BLOCKED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".ssh",
    ".aws",
    "secrets",
}
BLOCKED_PARTS = (
    "secret",
    "credential",
    ".env",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_ed25519",
)


def allowed_root() -> Path:
    value = os.environ.get("CRITIQLY_ALLOWED_ROOT")
    if not value:
        raise RuntimeError("CRITIQLY_ALLOWED_ROOT is not set")
    return Path(value).resolve(strict=True)


def safe_path(relative: str) -> Path:
    root = allowed_root()
    pure = PurePosixPath(relative.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or ":" in relative:
        raise ValueError("Only relative paths inside the workspace are allowed")
    lowered = [p.lower() for p in pure.parts]
    if any(p in BLOCKED_DIRS for p in lowered) or any(
        bad in p for p in lowered for bad in BLOCKED_PARTS
    ):
        raise ValueError("That path is protected")
    path = root
    for part in pure.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Symlinks are not allowed")
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Path escapes the workspace")
    return resolved


def visible_files(limit: int = 500) -> list[str]:
    root = allowed_root()
    found: list[str] = []
    for directory, subdirs, files in root.walk(follow_symlinks=False):
        subdirs[:] = sorted(d for d in subdirs if d.lower() not in BLOCKED_DIRS)
        for name in sorted(files):
            relative = (directory / name).relative_to(root).as_posix()
            try:
                if not (directory / name).is_symlink():
                    safe_path(relative)
                    found.append(relative)
            except ValueError:
                continue
            if len(found) >= limit:
                return found
    return found
