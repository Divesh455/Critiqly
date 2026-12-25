import sys
from pathlib import Path

import pytest

from app.core.errors import PatchRejected
from app.rag.chunker import chunk_text
from app.rag.scanner import scan_repository
from app.schemas.agents import Edit
from app.services.patch_service import apply_to_worktree, build_patch
from mcp_servers.testing_server.sandbox import docker_command, run_profile

needs_symlinks = pytest.mark.skipif(
    sys.platform == "win32", reason="creating symlinks needs extra rights on Windows"
)


@pytest.mark.parametrize(
    "path",
    [
        "../x.py",
        "/etc/passwd",
        "C:/x.py",
        "a/../../x",
        ".env",
        ".git/config",
        "conftest.py",
        ".github/workflows/ci.yml",
        "secrets/a.py",
    ],
)
def test_patch_rejects_dangerous_paths(tmp_path, path):
    with pytest.raises(PatchRejected):
        build_patch(tmp_path, [Edit(path=path, replace="x")])


@needs_symlinks
def test_patch_rejects_symlink_escape(tmp_path):
    (tmp_path / "repo").mkdir()
    (tmp_path / "outside").mkdir()
    (tmp_path / "repo" / "link").symlink_to(tmp_path / "outside")
    with pytest.raises(PatchRejected):
        build_patch(tmp_path / "repo", [Edit(path="link/a.py", replace="x")])


def test_patch_needs_one_exact_match(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\nx = 1\n")
    with pytest.raises(PatchRejected):
        build_patch(tmp_path, [Edit(path="a.py", search="x = 1", replace="x = 2")])


def test_apply_changes_only_the_copy_and_detects_drift(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    patch = build_patch(repo, [Edit(path="a.py", search="x = 1\ny = 2", replace="x = 3\ny = 2")])
    apply_to_worktree(repo, tmp_path / "copy", patch)
    assert (tmp_path / "copy" / "a.py").read_bytes() == b"x = 3\r\ny = 2\r\n"
    assert (repo / "a.py").read_bytes() == b"x = 1\r\ny = 2\r\n"
    (repo / "a.py").write_text("changed\n")
    with pytest.raises(PatchRejected):
        apply_to_worktree(repo, tmp_path / "copy", patch)


@needs_symlinks
def test_scanner_skips_secrets_binaries_ignored_and_links(tmp_path):
    for name, data in {
        "ok.py": b"a = 1\n",
        ".env": b"K=1",
        "my_secret.py": b"k",
        "bin.py": b"\x00\x01",
        "ignored.py": b"z",
        ".gitignore": b"ignored.py\n",
    }.items():
        (tmp_path / name).write_bytes(data)
    (tmp_path / "link.py").symlink_to(tmp_path / "ok.py")
    assert [f[0] for f in scan_repository(tmp_path, 1000, 100)] == ["ok.py"]


def test_python_chunks_keep_functions_whole():
    chunks = chunk_text("import os\n\n\n@dec\ndef f():\n    return 1\n", "python")
    function = next(c for c in chunks if c.symbol == "f")
    assert (function.start_line, function.end_line) == (4, 6)


def test_sandbox_is_locked_down():
    command = " ".join(docker_command("pytest", Path("/w"), "n", "img"))
    for flag in (
        "--network none",
        "--cap-drop ALL",
        "no-new-privileges",
        "--read-only",
        "--user 10001",
        "readonly",
        "--pids-limit",
        "--memory",
    ):
        assert flag in command
    assert "docker.sock" not in command
    with pytest.raises(ValueError):
        run_profile("rm -rf /", Path("/w"))
