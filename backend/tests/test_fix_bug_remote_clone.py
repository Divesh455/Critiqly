from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from app.database.models import Repository, Task, User, Workspace
from app.database.session import session_factory
from app.services import task_service
from tests.conftest import signup


def test_remote_github_investigate_issue_uses_temp_clone_and_cleans_up(client, tmp_path):
    headers = signup(client, "bugfixremote@example.com")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    with session_factory()() as db:
        user = db.get(User, __import__("uuid").UUID(me["id"]))
        ws = Workspace(owner_id=user.id, name="remote-fix-ws")
        db.add(ws)
        db.flush()
        repo = Repository(
            workspace_id=ws.id,
            provider="github",
            name="octocat/app",
            relative_path="github:777",
            github_repo_id="777",
            github_owner="octocat",
            github_repo="app",
            repository_full_name="octocat/app",
            index_status="ready",
        )
        db.add(repo)
        db.flush()
        task = Task(
            user_id=user.id,
            repository_id=repo.id,
            task_type="investigate_issue",
            input_text="Fix bug in app.py",
            run_tests=False,
            status="queued",
            workflow_version="6",
            chat_model="gemini-2.5-flash",
        )
        db.add(task)
        db.commit()
        tid = task.id

    clone_dir = tmp_path / "cloned_repo"
    clone_dir.mkdir()
    lifecycle: list[str] = []

    @contextmanager
    def fake_temp_clone(owner, repo_name, github_token=None):
        assert owner == "octocat"
        assert repo_name == "app"
        lifecycle.append("entered")
        try:
            yield clone_dir, "abc1234"
        finally:
            lifecycle.append("exited")

    captured: dict = {}
    fake_graph = MagicMock()

    def fake_stream(graph_input, config):
        captured["repo_root"] = graph_input["repo_root"]
        yield {}

    fake_graph.stream.side_effect = fake_stream
    fake_graph.get_state.return_value = MagicMock(
        next=(), values={"result": {"outcome": "no_valid_patch", "reason": "none"}}
    )

    with (
        patch("app.services.task_service.temporary_github_clone", fake_temp_clone),
        patch("app.services.task_service.get_graph", return_value=fake_graph),
    ):
        task_service.run_task(tid, resume=False)

    assert captured["repo_root"] == str(clone_dir)
    assert lifecycle == ["entered", "exited"]
