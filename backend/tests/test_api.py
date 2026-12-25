import shutil
import subprocess

import pytest

from tests.conftest import indexed_repo, signup
from tests.fakes import FIX

SANDBOX_READY = (
    bool(shutil.which("docker"))
    and subprocess.run(
        ["docker", "image", "inspect", "critiqly-sandbox:latest"], capture_output=True
    ).returncode
    == 0
)


def start(client, headers, repo, kind="investigate_issue", run_tests=False):
    task = client.post(
        f"/api/v1/repositories/{repo}/tasks",
        headers=headers,
        json={
            "task_type": kind,
            "input_text": "CSV import fails on an empty date",
            "options": {"run_tests": run_tests},
        },
    )
    assert task.status_code == 202, task.text
    return client.get(f"/api/v1/tasks/{task.json()['id']}", headers=headers).json()


def decide(client, headers, task_id, decision):
    approval = client.get(f"/api/v1/tasks/{task_id}/approvals", headers=headers).json()[0]
    return client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        json={"decision": decision},
        headers=headers,
    )


def test_question_keeps_only_real_citations(client):
    headers = signup(client)
    task = start(client, headers, indexed_repo(client, headers), "ask_question")
    assert task["status"] == "completed", task
    assert task["result"]["citations"] == []
    assert any("csv_import.py" in s for s in task["result"]["retrieved"])


def test_patch_waits_for_approval_then_rejects(client):
    headers = signup(client)
    task = start(client, headers, indexed_repo(client, headers))
    assert task["status"] == "awaiting_approval", task
    assert "+    if not value.strip():" in task["result"]["diff"]
    assert decide(client, headers, task["id"], "rejected").status_code == 202
    after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert after["result"]["outcome"] == "rejected"
    assert decide(client, headers, task["id"], "approved").status_code == 409


def test_invalid_patch_stops_after_retry_budget(client, llm):
    llm.edits = [FIX.model_copy(update={"path": "../escape.py"})]
    headers = signup(client)
    task = start(client, headers, indexed_repo(client, headers))
    assert task["result"]["outcome"] == "no_valid_patch", task
    assert llm.calls.count("PatchProposal") == 3


def test_cancel_expires_approval(client):
    headers = signup(client)
    task = start(client, headers, indexed_repo(client, headers))
    assert client.post(f"/api/v1/tasks/{task['id']}/cancel", headers=headers).status_code == 200
    assert decide(client, headers, task["id"], "approved").status_code == 409


def test_other_users_cannot_see_or_approve(client):
    owner = signup(client)
    repo = indexed_repo(client, owner)
    task = start(client, owner, repo)
    approval = client.get(f"/api/v1/tasks/{task['id']}/approvals", headers=owner).json()[0]
    intruder = signup(client, "other@example.com")
    for url in (
        f"/api/v1/repositories/{repo}",
        f"/api/v1/tasks/{task['id']}",
        f"/api/v1/tasks/{task['id']}/events",
    ):
        assert client.get(url, headers=intruder).status_code == 404
    reply = client.post(
        f"/api/v1/approvals/{approval['id']}/decision",
        json={"decision": "approved"},
        headers=intruder,
    )
    assert reply.status_code == 404


def test_cookie_requests_need_csrf_header(client):
    reply = client.post(
        "/api/v1/auth/register", json={"email": "c@example.com", "password": "a-long-password"}
    )
    assert reply.status_code == 201
    assert client.post("/api/v1/workspaces", json={"name": "w"}).status_code == 403
    ok = client.post(
        "/api/v1/workspaces", json={"name": "w"}, headers={"X-Requested-With": "critiqly"}
    )
    assert ok.status_code == 201


def test_repository_path_cannot_escape(client):
    headers = signup(client)
    workspace = client.post("/api/v1/workspaces", json={"name": "w"}, headers=headers).json()
    for path in ("../", "/etc", "."):
        reply = client.post(
            f"/api/v1/workspaces/{workspace['id']}/repositories",
            json={"name": "x", "path": path},
            headers=headers,
        )
        assert reply.status_code == 400, path


@pytest.mark.skipif(not SANDBOX_READY, reason="Docker sandbox image is not available")
def test_approved_patch_passes_tests_in_sandbox(client):
    headers = signup(client)
    task = start(client, headers, indexed_repo(client, headers), run_tests=True)
    decide(client, headers, task["id"], "approved")
    after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert after["result"]["tests"]["status"] == "passed", after
