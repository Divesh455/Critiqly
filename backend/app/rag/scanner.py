"""Find the files that are safe and useful to index."""

from collections.abc import Iterator
from pathlib import Path

import pathspec

LANGUAGES = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".vue": "vue",
    ".svelte": "svelte",
    ".java": "java",
    ".kt": "kotlin",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".php": "php",
    ".rb": "ruby",
    ".sql": "sql",
    ".sh": "shell",
    ".xml": "xml",
    ".gradle": "gradle",
    ".md": "markdown",
    ".rst": "rst",
    ".txt": "text",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".ini": "ini",
    ".cfg": "ini",
}
EXCLUDED_DIRS = {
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
SENSITIVE_PATTERNS = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_ed25519*",
    "*credential*",
    "*secret*",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "*.lock",
    "package-lock.json",
]
_sensitive = pathspec.PathSpec.from_lines("gitignore", SENSITIVE_PATTERNS)


def is_sensitive(relative: str) -> bool:
    parts = Path(relative).parts
    lowered = relative.lower()
    return any(p.lower() in EXCLUDED_DIRS for p in parts[:-1]) or _sensitive.match_file(lowered)


def scan_repository(root: Path, max_bytes: int, max_files: int) -> Iterator[tuple[str, str, str]]:
    """Yield (relative_path, language, text). Symlinks are never followed."""
    ignore_file = root / ".gitignore"
    lines = (
        ignore_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        if ignore_file.is_file()
        else []
    )
    ignored = pathspec.PathSpec.from_lines("gitignore", lines)
    count = 0
    for directory, subdirs, files in root.walk(follow_symlinks=False):
        subdirs[:] = sorted(
            d
            for d in subdirs
            if d.lower() not in EXCLUDED_DIRS
            and not ignored.match_file((directory / d).relative_to(root).as_posix() + "/")
        )
        for name in sorted(files):
            path = directory / name
            relative = path.relative_to(root).as_posix()
            language = LANGUAGES.get(path.suffix.lower())
            if (
                language is None
                or path.is_symlink()
                or is_sensitive(relative)
                or ignored.match_file(relative)
                or path.stat().st_size > max_bytes
            ):
                continue
            data = path.read_bytes()
            if b"\x00" in data:
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            count += 1
            if count > max_files:
                return
            yield relative, language, text
