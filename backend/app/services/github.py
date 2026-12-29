import json
import re

from cryptography.exceptions import InvalidTag

from app.agent.mcp.client import MCPClientError, build_arguments, call_github_tool
from app.config import settings
from app.services.integrations import decrypt_token


MAX_RESULT_LENGTH = max(1, settings.AI_TOOL_RESULT_MAX_CHARS)
OPERATIONS = {
    "file": "get_file_contents", "tree": "get_repository_tree", "branches": "list_branches", "tags": "list_tags",
    "commits": "list_commits", "commit": "get_commit", "search_code": "search_code", "issue": "issue_read",
    "pull_request": "pull_request_read", "issues": "list_issues", "search_issues": "search_issues",
    "pull_requests": "list_pull_requests", "search_pull_requests": "search_pull_requests", "find_in_file": "get_file_contents",
}


def _branch(ref):
    return f"ветка: {ref}" if ref else "основная ветка"


def _bounded(text):
    if len(text) <= MAX_RESULT_LENGTH:
        return text
    marker = "\n[Ответ усечён. Продолжите чтение со следующего окна или уточните запрос.]"
    return text[:max(0, MAX_RESULT_LENGTH - len(marker))] + marker


def _text(result):
    return "\n".join(item.get("text", "") for item in result.get("content", []) if item.get("type") == "text")


def _parse_json(text):
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return None


def _format_file(path, ref, raw, start_line=1, max_lines=250):
    branch = ref or "основная"
    if len(raw.encode("utf-8", errors="replace")) > 1_000_000 or "Файл больше 1 МБ" in raw:
        return f"Файл {path}, ветка {branch}: файл слишком большой; содержимое недоступно, используйте поиск по коду."
    parsed = _parse_json(raw)
    if path.endswith("/") or not path:
        rows = parsed if isinstance(parsed, list) else (parsed if isinstance(parsed, dict) and isinstance(parsed.get("entries"), list) else None)
        if rows is not None:
            lines = []
            for item in rows:
                name = str(item.get("name") or item.get("path") or "")
                if item.get("type") == "dir" or item.get("type") == "tree":
                    name = name.rstrip("/") + "/"
                lines.append(name)
            return _bounded(f"Каталог {path or '/'}, {_branch(ref)}:\n" + "\n".join(lines))
    lines = raw.splitlines()
    total = len(lines)
    start_line = max(1, start_line)
    max_lines = max(1, min(600, max_lines))
    end = min(total, start_line + max_lines - 1)
    selected = []
    for number, line in enumerate(lines[start_line - 1:end], start_line):
        if len(line) > 1000:
            line = line[:1000] + "… [строка обрезана]"
        selected.append(f"{number}: {line}")
    shown_end = start_line + len(selected) - 1
    continuation = f", продолжение: start_line={shown_end + 1}" if shown_end < total else ""
    header = f"Файл {path}, ветка {branch}, всего {total} строк, показаны {start_line}–{shown_end}{continuation}:"
    marker = "\n[Ответ усечён по лимиту. Продолжите чтение со следующего окна.]"
    kept = []
    size = len(header) + 1
    for line in selected:
        extra = len(line) + (1 if kept else 0)
        if size + extra + len(marker) > MAX_RESULT_LENGTH:
            break
        kept.append(line)
        size += extra
    if len(kept) != len(selected):
        shown_end = start_line + len(kept) - 1
        header = f"Файл {path}, ветка {branch}, всего {total} строк, показаны {start_line}–{shown_end}, продолжение: start_line={shown_end + 1}:"
        return header + "\n" + "\n".join(kept) + marker
    return header + "\n" + "\n".join(kept)


def _format_tree(raw, ref, offset=0, recursive=True, prefix=""):
    value = _parse_json(raw)
    rows = value if isinstance(value, list) else value.get("tree", value.get("entries", [])) if isinstance(value, dict) else []
    if not isinstance(rows, list):
        rows = []
    prefix = prefix.rstrip("/")
    if not recursive:
        direct = []
        for item in rows:
            path = str(item.get("path", ""))
            if prefix and not path.startswith(prefix + "/"):
                continue
            relative = path[len(prefix) + 1:] if prefix else path
            if relative and "/" not in relative:
                direct.append(item)
        rows = direct
    page = rows[offset:offset + 300]
    lines = []
    for item in page:
        path = str(item.get("path", ""))
        if item.get("type") in {"tree", "dir", "directory"}:
            lines.append(path.rstrip("/") + "/")
        else:
            lines.append(f"{path} ({item.get('size', 0)})")
    suffix = f"\nПродолжение: offset={offset + len(page)}" if offset + len(page) < len(rows) else ""
    if isinstance(value, dict) and (value.get("truncated") or value.get("truncated") is True):
        suffix += "\nGitHub сообщил, что дерево обрезано."
    return _bounded(f"Дерево репозитория, {_branch(ref)}:\n" + "\n".join(lines) + suffix)


def _format_branches(raw):
    value = _parse_json(raw)
    rows = value if isinstance(value, list) else value.get("branches", []) if isinstance(value, dict) else []
    if not isinstance(rows, list):
        return raw
    lines = []
    marked = False
    for item in rows:
        name = str(item.get("name", ""))
        sha = str(item.get("sha", ""))
        is_default = item.get("isDefault", item.get("is_default", item.get("default")))
        marked = marked or is_default is True
        line = f"{name} ({sha})" if sha else name
        if is_default is True:
            line += " — ветка по умолчанию"
        lines.append(line)
    return _bounded("Ветки репозитория:\n" + "\n".join(lines))


def _find(path, ref, raw, needle):
    lines = raw.splitlines()
    matches = [index for index, line in enumerate(lines) if needle.casefold() in line.casefold()]
    title = f"Файл {path}, ветка {ref or 'основная'}, всего {len(lines)} строк, совпадений: {len(matches)}."
    if not matches:
        return title + f" Строка «{needle}» в файле {path} на ветке {ref or 'основная'} не найдена (всего {len(lines)} строк)."
    windows = []
    for index in matches[:20]:
        window = (max(0, index - 2), min(len(lines), index + 3))
        if windows and window[0] <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1], window[1]))
        else:
            windows.append(window)
    excerpts = []
    for start, end in windows:
        for index in range(start, end):
            line = lines[index]
            if len(line) > 200:
                line = line[:197] + "…"
            excerpts.append(f"{index + 1}: {line}")
    if len(matches) > 20:
        excerpts.append(f"Ещё {len(matches) - 20} совпадений не показано, уточните запрос или прочитайте окно через start_line.")
    return _bounded(title + "\n" + "\n".join(excerpts))


async def read_github_resource(token_encrypted: str, owner: str, repository: str, operation: str, query: str = "", **options) -> dict:
    base = {"source": "github", "untrusted": True}
    if operation not in OPERATIONS:
        return {**base, "error": "unsupported_operation"}
    try:
        token = decrypt_token(token_encrypted)
    except (InvalidTag, ValueError, UnicodeDecodeError):
        return {**base, "error": "credential_unavailable"}
    tool_name = OPERATIONS[operation]
    args = dict(options)
    if operation in {"file", "find_in_file"}:
        path = query if operation == "file" else options.get("path", "")
        args["path"] = path
    elif operation in {"search_code", "search_issues", "search_pull_requests"}:
        args["query"] = query
    elif operation == "issue":
        args["number"] = options.get("number")
    elif operation == "pull_request":
        args["number"] = options.get("number")
    try:
        build_arguments(owner, repository, tool_name, args)
    except MCPClientError as error:
        return {**base, "error": str(error)}
    try:
        result = await call_github_tool(token, owner, repository, tool_name, args)
        raw = _text(result)
        if operation == "file":
            data = _format_file(query, options.get("ref"), raw, options.get("start_line", 1), options.get("max_lines", 250))
        elif operation == "find_in_file":
            data = _find(options.get("path", ""), options.get("ref"), raw, options.get("text", ""))
        elif operation == "tree":
            data = _format_tree(raw, options.get("ref"), options.get("offset", 0), options.get("recursive", True), options.get("path_prefix", ""))
        elif operation == "branches":
            data = _format_branches(raw)
        else:
            data = _bounded(f"{_branch(options.get('ref'))}\n{raw}")
        return {**base, "data": data}
    except MCPClientError as error:
        return {**base, "error": str(error)}
