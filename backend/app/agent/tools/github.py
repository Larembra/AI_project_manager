from typing import Literal
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.context import AgentContext
from app.agent.tools.registry import tool
from app.models.project_integration import ProjectIntegration
from app.services.github import read_github_resource


SEARCH_DESCRIPTION = "Пустой результат поиска не доказывает отсутствие. search_code ищет только по основной ветке; поддерживает слова, точные фразы в кавычках, OR, NOT, path:, filename:, extension:, language:, но не регулярные выражения, маски и symbol:. Для других веток используй дерево файлов и find_in_file."
REF_DESCRIPTION = "Ветка, тег или SHA; необязателен и по умолчанию означает основную ветку."
GITHUB_TOOL_ALLOWLIST = {
    "github_read_file": "file", "github_find_in_file": "find_in_file", "github_repository_tree": "tree",
    "github_list_branches": "branches", "github_list_tags": "tags", "github_list_issues": "issues",
    "github_search_issues": "search_issues", "github_list_pull_requests": "pull_requests",
    "github_search_pull_requests": "search_pull_requests", "github_list_commits": "commits",
    "github_get_commit": "commit", "github_search_code": "search_code", "github_read_issue": "issue",
    "github_read_pull_request": "pull_request",
}


class NoArguments(BaseModel):
    pass


class FileArgs(BaseModel):
    path: str = Field(default="", max_length=500, description="Путь к файлу или каталогу. Пустое значение означает корень репозитория.")
    ref: str | None = Field(default=None, description=REF_DESCRIPTION)
    start_line: int = Field(default=1, ge=1, description="Первая строка окна; по умолчанию 1.")
    max_lines: int = Field(default=250, ge=1, le=600, description="Максимум строк; по умолчанию 250, верхний предел 600.")


class FindArgs(BaseModel):
    path: str = Field(max_length=500, description="Путь к файлу.")
    text: str = Field(min_length=1, max_length=300, description="Искомая подстрока; сравнение без учёта регистра, регулярные выражения не используются.")
    ref: str | None = Field(default=None, description=REF_DESCRIPTION)


class TreeArgs(BaseModel):
    path_prefix: str = Field(default="", max_length=500, description="Показывать дерево от этого пути; по умолчанию корень.")
    ref: str | None = Field(default=None, description=REF_DESCRIPTION)
    recursive: bool = Field(default=True, description="Включать вложенные каталоги; по умолчанию true.")
    offset: int = Field(default=0, ge=0, description="Смещение для следующей страницы; по умолчанию 0.")


class RefArgs(BaseModel):
    ref: str | None = Field(default=None, description=REF_DESCRIPTION)


class CommitArgs(BaseModel):
    ref: str | None = Field(default=None, description=REF_DESCRIPTION)
    path: str | None = Field(default=None, max_length=500, description="Необязательный фильтр по пути файла.")


class CommitReadArgs(BaseModel):
    sha: str = Field(description="SHA коммита или имя ветки; обязательный аргумент.")


class SearchArgs(BaseModel):
    query: str = Field(min_length=1, max_length=300, description=f"Обязательный поисковый запрос. {SEARCH_DESCRIPTION}")


class ReadNumberArgs(BaseModel):
    number: int = Field(ge=1, description="Положительный номер issue или pull request.")


class IssueReadArgs(ReadNumberArgs):
    method: Literal["get", "get_comments", "get_labels"] = Field(default="get", description="Что читать: issue, комментарии или labels. По умолчанию get.")


class PullRequestReadArgs(ReadNumberArgs):
    method: Literal["get", "get_diff", "get_files", "get_reviews", "get_review_comments", "get_comments", "get_status"] = Field(default="get", description="Что читать: описание, diff, файлы, ревью, комментарии или статус. По умолчанию get.")


class IssueListArgs(BaseModel):
    state: Literal["open", "closed", "all"] = Field(default="open", description="Статус: open, closed или all. По умолчанию open; для проверки наличия issues любого статуса передай all.")


class PullListArgs(BaseModel):
    state: Literal["open", "closed", "all"] = Field(default="open", description="Статус pull request: open, closed или all. По умолчанию open. Если пользователь спрашивает, есть ли PR вообще или просит все PR, обязательно передай all; пустой ответ для open не означает, что закрытых PR нет.")
    base: str | None = Field(default=None, description="Необязательное имя базовой ветки, например main.")
    head_branch: str | None = Field(default=None, description="Необязательное имя исходной ветки без owner:; код добавит владельца репозитория.")


async def call_github_tool(context: AgentContext, name: str, arguments: dict) -> dict:
    operation = GITHUB_TOOL_ALLOWLIST.get(name)
    if not operation or not context.project_id:
        return {"source": "github", "untrusted": True, "error": "tool_not_available"}
    result = await context.db.execute(select(ProjectIntegration).where(ProjectIntegration.project_id == context.project_id, ProjectIntegration.provider == "github"))
    integration = result.scalar_one_or_none()
    if not integration or not integration.token_encrypted:
        return {"source": "github", "untrusted": True, "error": "integration_not_configured"}
    try:
        args = normalize_tool_arguments(name, arguments or {})
    except Exception:
        return {"source": "github", "untrusted": True, "error": "invalid_arguments"}
    if operation in {"file"}:
        path = args.pop("path", "")
        return await read_github_resource(integration.token_encrypted, integration.repo_owner, integration.repo_name, operation, path, **args)
    if operation == "find_in_file":
        text = args.pop("text", "")
        return await read_github_resource(integration.token_encrypted, integration.repo_owner, integration.repo_name, operation, text, **args)
    if operation in {"search_code", "search_issues", "search_pull_requests"}:
        query = args.pop("query", "")
        return await read_github_resource(integration.token_encrypted, integration.repo_owner, integration.repo_name, operation, query, **args)
    return await read_github_resource(integration.token_encrypted, integration.repo_owner, integration.repo_name, operation, **args)


TOOL_ARGUMENT_MODELS = {name: model for name, _, model in [
    ("github_read_file", "", FileArgs), ("github_find_in_file", "", FindArgs), ("github_repository_tree", "", TreeArgs),
    ("github_list_branches", "", NoArguments), ("github_list_tags", "", NoArguments), ("github_list_issues", "", IssueListArgs),
    ("github_search_issues", "", SearchArgs), ("github_list_pull_requests", "", PullListArgs),
    ("github_search_pull_requests", "", SearchArgs), ("github_list_commits", "", CommitArgs),
    ("github_get_commit", "", CommitReadArgs), ("github_search_code", "", SearchArgs),
    ("github_read_issue", "", IssueReadArgs), ("github_read_pull_request", "", PullRequestReadArgs),
]}


def normalize_tool_arguments(name: str, arguments: dict | None) -> dict:
    model = TOOL_ARGUMENT_MODELS.get(name)
    if model is None:
        return {}
    return model.model_validate(arguments or {}).model_dump()


def _handler(name):
    async def invoke(context, arguments):
        return await call_github_tool(context, name, arguments or {})
    return invoke


def _visible(context):
    return context.project_id is not None and context.github_enabled


TOOL_DEFINITIONS = [
    ("github_read_file", "Читает окно файла или просматривает каталог. ref необязателен и по умолчанию означает основную ветку.", FileArgs),
    ("github_find_in_file", "Ищет подстроку без учёта регистра в файле и показывает контекст. ref необязателен и по умолчанию означает основную ветку.", FindArgs),
    ("github_repository_tree", "Показывает дерево файлов на выбранной ветке. ref необязателен и по умолчанию означает основную ветку.", TreeArgs),
    ("github_list_branches", "Показывает ветки привязанного репозитория.", NoArguments),
    ("github_list_tags", "Показывает теги привязанного репозитория.", NoArguments),
    ("github_list_issues", "Показывает issues привязанного репозитория. По умолчанию state=open; передай state=all, если нужно проверить открытые и закрытые issues.", IssueListArgs),
    ("github_search_issues", "Ищет issues привязанного репозитория.", SearchArgs),
    ("github_list_pull_requests", "Показывает pull requests привязанного репозитория. По умолчанию state=open, поэтому пустой ответ не исключает закрытые PR. Для полного списка обязательно вызывай с state=all; для закрытых — state=closed. Аргументы base и head_branch необязательны и по умолчанию не фильтруют список.", PullListArgs),
    ("github_search_pull_requests", "Ищет pull requests привязанного репозитория.", SearchArgs),
    ("github_list_commits", "Показывает историю выбранной ветки или файла. ref необязателен и по умолчанию означает основную ветку.", CommitArgs),
    ("github_get_commit", "Показывает изменения коммита.", CommitReadArgs),
    ("github_search_code", f"Ищет код в основной ветке. {SEARCH_DESCRIPTION}", SearchArgs),
    ("github_read_issue", "Читает issue и его комментарии.", IssueReadArgs),
    ("github_read_pull_request", "Читает pull request, diff, файлы и ревью.", PullRequestReadArgs),
]


for _name, _description, _model in TOOL_DEFINITIONS:
    tool(_name, _description, _model, "read", _visible)(_handler(_name))
