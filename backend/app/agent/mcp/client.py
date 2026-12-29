import re
from urllib.parse import urlparse

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import settings


READ_ONLY_TOOLS = frozenset({
    "get_file_contents", "get_repository_tree", "list_branches", "list_tags", "list_commits", "get_commit",
    "search_code", "issue_read", "pull_request_read", "list_issues", "search_issues", "list_pull_requests",
    "search_pull_requests",
})


class MCPClientError(Exception):
    pass


def build_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-MCP-Readonly": "true", "X-MCP-Toolsets": "repos,issues,pull_requests,git", "User-Agent": "Soprano-Project-Advisor"}


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if not parsed.hostname or parsed.username or parsed.password or (parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"})):
        raise MCPClientError("github_mcp_url_invalid")


def _safe_ref(value):
    if value is None:
        return None
    value = str(value)
    if len(value) > 200 or value.startswith("-") or ".." in value or not re.fullmatch(r"[A-Za-z0-9._/-]+", value):
        raise MCPClientError("invalid_ref")
    return value


def _safe_path(value):
    value = str(value or "")
    if len(value) > 500 or ".." in value or "\\" in value or not re.fullmatch(r"[A-Za-z0-9._/@+ -]*", value):
        raise MCPClientError("invalid_path")
    return value


def _clean_query(query, allow_pr=False):
    query = re.sub(r"\s+", " ", str(query or "")).strip()
    qualifiers = r"(?:repo|org|user|owner)"
    query = re.sub(rf"(?i)(?<!\S)-?{qualifiers}:[^\s]+", " ", query)
    query = re.sub(r"\s+", " ", query).strip()
    if not query or len(query) > 300:
        raise MCPClientError("invalid_query")
    return query


def build_arguments(owner: str, repository: str, tool_name: str, arguments: dict) -> dict:
    if tool_name not in READ_ONLY_TOOLS:
        raise MCPClientError("tool_not_allowed")
    args = arguments or {}
    result = {"owner": owner, "repo": repository}
    if tool_name == "get_file_contents":
        result["path"] = _safe_path(args.get("path", ""))
        if args.get("ref") is not None:
            result["ref"] = _safe_ref(args["ref"])
    elif tool_name == "get_repository_tree":
        ref = _safe_ref(args.get("ref"))
        if ref is not None:
            result["tree_sha"] = ref
        result.update(recursive=bool(args.get("recursive", False)), path_filter=_safe_path(args.get("path_prefix", "")))
    elif tool_name in {"list_branches", "list_tags"}:
        result["perPage"] = 100
    elif tool_name == "list_commits":
        if args.get("ref") is not None:
            result["sha"] = _safe_ref(args["ref"])
        if args.get("path") is not None:
            result["path"] = _safe_path(args["path"])
        result["perPage"] = 100
    elif tool_name == "get_commit":
        result["sha"] = _safe_ref(args.get("sha"))
    elif tool_name.startswith("search_"):
        result = {"query": f"repo:{owner}/{repository} {_clean_query(args.get('query'), tool_name == 'search_pull_requests')}", "perPage": 20}
    elif tool_name in {"issue_read", "pull_request_read"}:
        number = args.get("number")
        if not isinstance(number, int) or number < 1:
            raise MCPClientError("invalid_number")
        methods = {"issue_read": {"get", "get_comments", "get_labels"}, "pull_request_read": {"get", "get_diff", "get_files", "get_reviews", "get_review_comments", "get_comments", "get_status"}}
        method = args.get("method", "get")
        if method not in methods[tool_name]:
            raise MCPClientError("invalid_method")
        result.update({"issue_number" if tool_name == "issue_read" else "pullNumber": number, "method": method})
    elif tool_name == "list_issues":
        state = args.get("state", "open")
        if state not in {"open", "closed", "all"}:
            raise MCPClientError("invalid_state")
        result.update(state=state, perPage=20)
    elif tool_name == "list_pull_requests":
        state = args.get("state", "open")
        if state not in {"open", "closed", "all"}:
            raise MCPClientError("invalid_state")
        result.update(state=state, perPage=20)
        for key in ("base",):
            if args.get(key):
                result[key] = _safe_ref(args[key])
        if args.get("head_branch"):
            result["head"] = f"{owner}:{_safe_ref(args['head_branch'])}"
    return result


def _exception_code(error):
    items = list(getattr(error, "exceptions", ()))
    if items:
        for item in items:
            code = _exception_code(item)
            if code:
                return code
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return {401: "github_token_invalid", 403: "github_access_forbidden_or_rate_limited", 404: "github_repository_or_file_not_found"}.get(status, f"github_http_{status}")
    return None


def _nested_client_error(error):
    if isinstance(error, MCPClientError):
        return error
    for item in getattr(error, "exceptions", ()):
        nested = _nested_client_error(item)
        if nested:
            return nested
    return None


async def call_github_tool(token: str, owner: str, repository: str, tool_name: str, arguments: dict) -> dict:
    payload = build_arguments(owner, repository, tool_name, arguments)
    url = settings.GITHUB_MCP_URL
    _validate_url(url)
    try:
        async with httpx.AsyncClient(headers=build_headers(token), timeout=httpx.Timeout(20.0, read=30.0)) as http_client:
            async with streamable_http_client(url, http_client=http_client) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    states = ("open", "closed") if tool_name in {"list_issues", "list_pull_requests"} and payload.get("state") == "all" else (None,)
                    results = []
                    for state in states:
                        current_payload = {**payload, "state": state} if state else payload
                        current = await session.call_tool(tool_name, current_payload)
                        if current.isError:
                            message = " ".join(str(getattr(block, "text", "") or "") for block in current.content if getattr(block, "type", "") == "text")
                            if token:
                                message = message.replace(token, "[токен удалён]")
                            message = re.sub(r"https?://\S+", "[ссылка удалена]", message)[:200]
                            hint = ". Проверьте ветку через list_branches." if (payload.get("ref") or payload.get("sha")) and re.search(r"not found|не найден|unknown ref", message, re.I) else ""
                            if hint:
                                message = message[:200 - len(hint)] + hint
                            raise MCPClientError(f"github_tool_error: {message}")
                        results.append((state, current))
        content = []
        for state, result in results:
            section = []
            for block in result.content:
                kind = getattr(block, "type", "")
                if kind == "text":
                    section.append({"type": "text", "text": block.text})
                elif kind == "resource":
                    resource = block.resource
                    section.append({"type": "text", "text": getattr(resource, "text", None) or "[бинарный файл пропущен]"})
                elif kind == "resource_link":
                    section.append({"type": "text", "text": "Файл больше 1 МБ, содержимое недоступно, используйте поиск по коду."})
            if state:
                content.append({"type": "text", "text": f"Статус {state}:\n" + "\n".join(item["text"] for item in section)})
            else:
                content.extend(section)
        return {"content": content}
    except MCPClientError:
        raise
    except Exception as error:
        nested = _nested_client_error(error)
        if nested:
            raise nested from error
        code = _exception_code(error) or "github_api_unavailable"
        raise MCPClientError(code) from error
