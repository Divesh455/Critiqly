from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import get_settings
from app.core.errors import ToolError
from app.services import mcp_client
from tests.conftest import signup


def test_deepwiki_transport_requires_https_and_never_sends_tokens(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "deepwiki_mcp_enabled", True)
    monkeypatch.setattr(settings, "deepwiki_mcp_url", "https://mcp.deepwiki.com/mcp")
    monkeypatch.setattr(settings, "github_token", "ghp_should_never_leak")

    transport = mcp_client._build_transport("deepwiki", Path("."))
    assert transport.url == "https://mcp.deepwiki.com/mcp"
    headers = getattr(transport, "headers", None) or {}
    assert "Authorization" not in headers

    monkeypatch.setattr(settings, "deepwiki_mcp_url", "http://mcp.deepwiki.com/mcp")
    with pytest.raises(ToolError, match="https://"):
        mcp_client._build_transport("deepwiki", Path("."))


def test_deepwiki_allowlist_and_repo_slug_validation(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "deepwiki_mcp_enabled", True)
    monkeypatch.setattr(settings, "deepwiki_mcp_url", "https://mcp.deepwiki.com/mcp")

    with pytest.raises(ToolError, match="allowlist"):
        mcp_client.call_tool("deepwiki", "delete_repo", {"repoName": "a/b"}, Path("."))

    for bad in ("", "just-one", "../evil/repo", "https://github.com/a/b", "a/b/c"):
        with pytest.raises(ToolError, match="owner/repo"):
            mcp_client._validate_deepwiki_args("read_wiki_structure", {"repoName": bad})

    with pytest.raises(ToolError, match="non-empty question"):
        mcp_client._validate_deepwiki_args(
            "ask_wiki_question", {"repoName": "fastapi/fastapi", "question": "   "}
        )


def test_deepwiki_maps_ask_wiki_question_to_ask_question(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "deepwiki_mcp_enabled", True)
    monkeypatch.setattr(settings, "deepwiki_mcp_url", "https://mcp.deepwiki.com/mcp")

    fake_tool = MagicMock()
    fake_tool.name = "ask_question"
    fake_result = MagicMock()
    fake_result.is_error = False
    fake_result.structured_content = None
    fake_result.data = None
    block = MagicMock()
    block.text = "FastAPI uses Starlette under the hood."
    fake_result.content = [block]

    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.list_tools = AsyncMock(return_value=[fake_tool])
    fake_client.call_tool = AsyncMock(return_value=fake_result)

    with patch("app.services.mcp_client.Client", return_value=fake_client):
        out = mcp_client.call_tool(
            "deepwiki",
            "ask_wiki_question",
            {"repoName": "fastapi/fastapi", "question": "How does routing work?"},
            Path("."),
        )

    assert out == {"text": "FastAPI uses Starlette under the hood."}
    fake_client.call_tool.assert_awaited_once_with(
        "ask_question",
        {"repoName": "fastapi/fastapi", "question": "How does routing work?"},
        timeout=30,
        raise_on_error=False,
    )


def test_mcp_servers_endpoint_includes_deepwiki(client):
    headers = signup(client, "deepwiki@example.com")
    resp = client.get("/api/v1/mcp/servers", headers=headers)
    assert resp.status_code == 200
    servers = {s["id"]: s for s in resp.json()}
    assert "deepwiki" in servers
    assert servers["deepwiki"]["transport"] == "streamable-http"
    assert servers["deepwiki"]["authenticated"] is False
    assert servers["deepwiki"]["source"] == "https://mcp.deepwiki.com/mcp"
