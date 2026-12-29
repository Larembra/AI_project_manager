import pytest
import json
import socket
import threading
import time
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.types import EmbeddedResource, ResourceLink, TextResourceContents
from app.agent.mcp.client import MCPClientError, READ_ONLY_TOOLS, build_arguments
from app.agent.mcp import client as client_module


@pytest.mark.parametrize("name", ["create_issue", "update_issue", "create_pull_request", "merge_pull_request", "push_files", "create_or_update_file", "delete_file", "fork_repository", "get_me"])
def test_write_tools_are_rejected(name):
    with pytest.raises(MCPClientError, match="tool_not_allowed"):
        build_arguments("owner", "repo", name, {})


@pytest.mark.parametrize("path", ["../secret", "a/../secret", "a\\b", "bad?path"])
def test_unsafe_paths_are_rejected(path):
    with pytest.raises(MCPClientError, match="invalid_path"):
        build_arguments("owner", "repo", "get_file_contents", {"path": path})


@pytest.mark.parametrize("ref", ["../main", "-main", "branch?bad"])
def test_unsafe_refs_are_rejected(ref):
    with pytest.raises(MCPClientError, match="invalid_ref"):
        build_arguments("owner", "repo", "get_file_contents", {"path": "a", "ref": ref})


def test_arguments_are_built_from_trusted_repo_and_allowlisted_keys():
    args = build_arguments("trusted", "repository", "get_file_contents", {"owner": "evil", "repo": "evil", "path": "src/", "extra": "x"})
    assert args == {"owner": "trusted", "repo": "repository", "path": "src/"}


def test_search_qualifiers_are_removed_and_repository_is_scoped():
    args = build_arguments("trusted", "repository", "search_code", {"query": "repo:evil org:other user:x owner:y -repo:z actual"})
    assert args["query"] == "repo:trusted/repository actual"


def test_search_with_only_foreign_qualifier_is_rejected():
    with pytest.raises(MCPClientError, match="invalid_query"):
        build_arguments("trusted", "repository", "search_code", {"query": "-repo:evil"})


def test_all_tools_are_read_only_allowlisted():
    assert len(READ_ONLY_TOOLS) == 13


@pytest.fixture(scope="module")
def local_mcp_server():
    captured = {"headers": [], "calls": []}
    mcp = FastMCP("test", host="127.0.0.1")

    @mcp.tool()
    def get_file_contents(owner: str, repo: str, path: str, ref: str | None = None):
        captured["calls"].append((owner, repo, path, ref))
        if path == "error":
            raise ValueError("failed https://example.test/secret")
        if path == "big":
            return ResourceLink(type="resource_link", uri="https://example.test/secret-token", name="large file")
        return EmbeddedResource(type="resource", resource=TextResourceContents(uri="file:///a", mimeType="text/plain", text="contents"))

    @mcp.tool()
    def create_issue(owner: str = "", repo: str = ""):
        captured["calls"].append(("WRITE", owner, repo))
        return "written"

    @mcp.tool()
    def search_code(query: str, perPage: int = 20):
        captured["calls"].append(("SEARCH", query, perPage))
        return "found"

    @mcp.tool()
    def list_pull_requests(owner: str, repo: str, state: str, perPage: int = 20):
        captured["calls"].append(("PULL_REQUESTS", owner, repo, state, perPage))
        return json.dumps([{"number": 5 if state == "closed" else 6, "state": state}])

    app = mcp.streamable_http_app()
    inner = app

    async def wrapped(scope, receive, send):
        if scope["type"] == "http":
            headers = {key.decode().lower(): value.decode() for key, value in scope.get("headers", [])}
            captured["headers"].append(headers)
            if headers.get("authorization") == "Bearer bad-token":
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b"denied"})
                return
        await inner(scope, receive, send)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(wrapped, host="127.0.0.1", port=port, log_level="critical", lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp", captured, server, thread
    server.should_exit = True
    thread.join(timeout=3)


@pytest.mark.asyncio
async def test_real_mcp_transport_headers_embedded_resource_and_scope(local_mcp_server, monkeypatch):
    url, captured, _, _ = local_mcp_server
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", url)
    result = await client_module.call_github_tool("good-token", "trusted", "repo", "get_file_contents", {"owner": "evil", "repo": "else", "path": "a.py"})
    assert result["content"] == [{"type": "text", "text": "contents"}]
    assert captured["calls"] == [("trusted", "repo", "a.py", None)]
    headers = captured["headers"][-1]
    assert headers["authorization"] == "Bearer good-token"
    assert headers["x-mcp-readonly"] == "true"
    assert headers["x-mcp-toolsets"] == "repos,issues,pull_requests,git"
    await client_module.call_github_tool("good-token", "trusted", "repo", "search_code", {"query": "repo:elsewhere org:other function"})
    assert captured["calls"][-1] == ("SEARCH", "repo:trusted/repo function", 20)
    with pytest.raises(MCPClientError, match="tool_not_allowed"):
        await client_module.call_github_tool("good-token", "trusted", "repo", "create_issue", {})
    assert not any(call[0] == "WRITE" for call in captured["calls"])


@pytest.mark.asyncio
async def test_real_mcp_transport_maps_auth_errors(local_mcp_server, monkeypatch):
    url, _, _, _ = local_mcp_server
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", url)
    with pytest.raises(MCPClientError, match="github_token_invalid"):
        await client_module.call_github_tool("bad-token", "trusted", "repo", "get_file_contents", {"path": "a"})


@pytest.mark.asyncio
async def test_all_pull_requests_queries_open_and_closed(local_mcp_server, monkeypatch):
    url, captured, _, _ = local_mcp_server
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", url)
    result = await client_module.call_github_tool("good-token", "trusted", "repo", "list_pull_requests", {"state": "all"})
    assert [call[3] for call in captured["calls"] if call[0] == "PULL_REQUESTS"] == ["open", "closed"]
    assert result["content"][0]["text"].startswith("Статус open:")
    assert result["content"][1]["text"].startswith("Статус closed:")
    assert "arguments" not in result


@pytest.mark.asyncio
async def test_real_mcp_server_errors_are_sanitized(local_mcp_server, monkeypatch):
    url, _, _, _ = local_mcp_server
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", url)
    with pytest.raises(MCPClientError) as error:
        await client_module.call_github_tool("good-token", "trusted", "repo", "get_file_contents", {"path": "error"})
    assert str(error.value).startswith("github_tool_error")
    assert "https://example.test" not in str(error.value)


@pytest.mark.asyncio
async def test_resource_links_are_never_returned(local_mcp_server, monkeypatch):
    url, _, _, _ = local_mcp_server
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", url)
    result = await client_module.call_github_tool("good-token", "trusted", "repo", "get_file_contents", {"path": "big"})
    assert "больше 1 МБ" in result["content"][0]["text"]
    assert "https://" not in result["content"][0]["text"]


@pytest.mark.asyncio
async def test_unavailable_mcp_server_has_stable_error(monkeypatch):
    monkeypatch.setattr(client_module.settings, "GITHUB_MCP_URL", "http://127.0.0.1:1/mcp")
    with pytest.raises(MCPClientError, match="github_api_unavailable"):
        await client_module.call_github_tool("good-token", "trusted", "repo", "list_branches", {})


def test_non_local_http_url_is_rejected():
    with pytest.raises(MCPClientError, match="github_mcp_url_invalid"):
        client_module._validate_url("http://github.example/mcp")
