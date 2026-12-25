from pathlib import Path

import pytest
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport

from app.core.config import get_settings
from app.core.errors import ToolError
from app.services import mcp_client
from tests.conftest import signup

DEMO_REPO = Path(__file__).resolve().parents[2] / "workspace" / "demo_repo"


def test_fastmcp_stdio_calls_local_filesystem_and_docs():
    listed = mcp_client.call_tool("filesystem", "list_files", {}, DEMO_REPO)
    assert "README.md" in listed["files"]

    docs = mcp_client.call_tool("documentation", "search_docs", {"query": "csv"}, DEMO_REPO)
    assert isinstance(docs.get("results"), list)

    tools = mcp_client.list_server_tools("filesystem", DEMO_REPO)
    assert {"list_files", "read_file", "search"} <= set(tools)


def test_official_github_transport_enforces_readonly_and_https(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "github_token", "ghp_test_token")
    monkeypatch.setattr(settings, "github_mcp_mode", "official")
    monkeypatch.setattr(settings, "github_mcp_url", "https://api.githubcopilot.com/mcp/")

    transport = mcp_client._build_transport("github", DEMO_REPO)
    assert isinstance(transport, StreamableHttpTransport)
    assert transport.headers["X-MCP-Readonly"] == "true"
    assert transport.headers["Authorization"] == "Bearer ghp_test_token"
    assert "repos" in transport.headers["X-MCP-Toolsets"]

    # Non-HTTPS remote URL must be rejected
    monkeypatch.setattr(settings, "github_mcp_url", "http://api.githubcopilot.com/mcp/")
    with pytest.raises(ToolError, match="https://"):
        mcp_client._build_transport("github", DEMO_REPO)

    # Local mode falls back to stdio transport
    monkeypatch.setattr(settings, "github_mcp_mode", "local")
    local_transport = mcp_client._build_transport("github", DEMO_REPO)
    assert isinstance(local_transport, StdioTransport)


def test_official_github_blocks_write_tools_and_normalizes(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "github_token", "ghp_test_token")
    monkeypatch.setattr(settings, "github_mcp_mode", "official")

    for forbidden in ("create_pull_request", "merge_pull_request", "create_or_update_file"):
        with pytest.raises(ToolError, match="allowlist"):
            mcp_client.call_tool("github", forbidden, {}, DEMO_REPO)

    name, args = mcp_client._map_official_github_call(
        "get_issue", {"owner": "octocat", "repo": "hello", "number": 7}, {"issue_read"}
    )
    assert name == "issue_read"
    assert args == {"method": "get", "owner": "octocat", "repo": "hello", "issue_number": 7}

    name, args = mcp_client._map_official_github_call(
        "get_repository", {"owner": "octocat", "repo": "hello"}, {"search_repositories"}
    )
    assert name == "search_repositories"
    assert args == {"query": "repo:octocat/hello"}

    norm_issues = mcp_client._normalize_official_github(
        "list_issues",
        {"issues": [{"number": 1, "title": "Bug", "pull_request": None}]},
    )
    assert norm_issues == {"items": [{"number": 1, "title": "Bug", "is_pull_request": False}]}

    norm_repo = mcp_client._normalize_official_github(
        "get_repository",
        {
            "items": [
                {
                    "full_name": "octocat/hello",
                    "description": "Demo",
                    "default_branch": "main",
                    "language": "Python",
                    "open_issues_count": 2,
                    "extra_ignored": "nope",
                }
            ]
        },
    )
    assert norm_repo == {
        "full_name": "octocat/hello",
        "description": "Demo",
        "default_branch": "main",
        "language": "Python",
        "open_issues_count": 2,
    }


def test_mcp_servers_endpoint_reports_fastmcp(client, monkeypatch):
    headers = signup(client, "mcp@example.com")
    settings = get_settings()
    monkeypatch.setattr(settings, "github_token", None)
    monkeypatch.setattr(settings, "github_mcp_mode", "auto")

    resp = client.get("/api/v1/mcp/servers", headers=headers).json()
    assert all(s["client"] == "fastmcp" for s in resp)
    gh = next(s for s in resp if s["id"] == "github")
    assert gh["transport"] == "stdio"

    monkeypatch.setattr(settings, "github_token", "ghp_test_token")
    resp2 = client.get("/api/v1/mcp/servers", headers=headers).json()
    gh2 = next(s for s in resp2 if s["id"] == "github")
    assert gh2["transport"] == "streamable-http"
    assert gh2["name"] == "GitHub Official MCP"


def test_official_github_falls_back_to_env_token_when_user_token_fails(monkeypatch):
    from unittest.mock import MagicMock, patch

    settings = get_settings()
    monkeypatch.setattr(settings, "github_token", "ghp_server_pat")
    monkeypatch.setattr(settings, "github_mcp_mode", "official")

    used_tokens = []

    class FakeClient:
        def __init__(self, transport):
            self.token = transport.headers["Authorization"].removeprefix("Bearer ")
            used_tokens.append(self.token)

        async def __aenter__(self):
            if self.token == "ghu_oauth_limited":
                raise RuntimeError("MCPError: insufficient scope")
            return self

        async def __aexit__(self, *args):
            return None

        async def list_tools(self):
            return [MagicMock(name="list_issues")]

        async def call_tool(self, name, args, timeout=30, raise_on_error=False):
            return MagicMock(
                is_error=False,
                structured_content={"issues": []},
                data=None,
                content=[],
            )

    with patch("app.services.mcp_client.Client", FakeClient):
        out = mcp_client.call_tool(
            "github",
            "list_issues",
            {"owner": "Divesh455", "repo": "Kino"},
            DEMO_REPO,
            github_token="ghu_oauth_limited",
        )
    assert out == {"items": []}
    assert used_tokens == ["ghu_oauth_limited", "ghp_server_pat"]


def test_list_commits_supports_path_filter_and_normalization():
    name, args = mcp_client._map_official_github_call(
        "list_commits",
        {"owner": "Divesh455", "repo": "Kino", "path": "/main.py"},
        {"list_commits"},
    )
    assert name == "list_commits"
    assert args == {"owner": "Divesh455", "repo": "Kino", "perPage": 15, "path": "main.py"}

    # Path traversal is dropped
    _, safe_args = mcp_client._map_official_github_call(
        "list_commits",
        {"owner": "Divesh455", "repo": "Kino", "path": "../../secret"},
        {"list_commits"},
    )
    assert "path" not in safe_args

    norm = mcp_client._normalize_official_github(
        "list_commits",
        {
            "items": [
                {
                    "sha": "ff738e592ae1bd3013d614d0d7f5cd5ba3b891f3",
                    "commit": {
                        "message": "Update main.py\n\nExtra details",
                        "author": {"name": "Divesh", "date": "2026-12-23T10:00:00Z"},
                    },
                }
            ]
        },
    )
    assert norm == {
        "items": [
            {
                "sha": "ff738e5",
                "message": "Update main.py",
                "author": "Divesh",
                "date": "2026-12-23T10:00:00Z",
            }
        ]
    }


