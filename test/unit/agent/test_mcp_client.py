import pytest
from app.agent.mcp.client import MCPClientError, call_github_tool


def test_mcp_client_rejects_write_or_unknown_tools_before_connecting():
    with pytest.raises(MCPClientError, match="tool_not_allowed"):
        call_github_tool("secret", "owner", "repo", "create_pull_request", {})


def test_github_client_rejects_unsafe_file_paths_before_connecting():
    for path in ("../secret", "a/../secret", "", "a\\b"):
        with pytest.raises(MCPClientError, match="invalid_path"):
            call_github_tool("secret", "owner", "repo", "get_file_contents", {"path": path})
