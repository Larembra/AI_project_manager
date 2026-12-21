from pydantic import BaseModel, Field
from app.agent.tools.schema import pydantic_to_gemini_schema
from app.agent.context import AgentContext
from app.agent.tools.registry import visible_tools
from app.agent.tools import tasks as task_tools
from app.agent.tools import github as github_tools
from app.agent.tools import projects as project_tools
from app.agent.tools import documents as document_tools
from app.agent.tools import members as member_tools


class NestedArgs(BaseModel):
    label: str = Field(description="Название")


class ToolArgs(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    priority: str = Field(default="medium", description="Приоритет")
    nested: NestedArgs
    tags: list[str] = Field(default_factory=list)


def test_pydantic_schema_converts_for_gemini():
    schema = pydantic_to_gemini_schema(ToolArgs)
    assert schema["type"] == "OBJECT"
    assert schema["properties"]["title"]["type"] == "STRING"
    assert schema["properties"]["nested"]["properties"]["label"]["description"] == "Название"
    assert schema["properties"]["tags"]["items"]["type"] == "STRING"
    assert set(schema["required"]) == {"title", "nested"}


def test_tool_registry_filters_by_agent_context():
    user = object()
    db = object()
    without_project = AgentContext(user=user, db=db, conversation_id="conversation")
    with_project = AgentContext(user=user, db=db, conversation_id="conversation", project_id="project")
    with_github = AgentContext(user=user, db=db, conversation_id="conversation", project_id="project", github_enabled=True)
    with_editor = AgentContext(user=user, db=db, conversation_id="conversation", organization_id="organization", project_id="project", github_enabled=True, can_edit_project=True, can_edit_tasks=True)
    organization_owner = AgentContext(user=user, db=db, conversation_id="conversation", organization_id="organization", can_edit_project=True, can_manage_members=True)
    assert {spec.name for spec in visible_tools(without_project)} == set()
    project_tools = {"list_project_tasks", "get_project_analytics", "update_task", "complete_task", "create_document", "update_document", "search_documents", "read_document"}
    assert {spec.name for spec in visible_tools(with_project)} == project_tools
    github_tools = {"github_read_file", "github_find_in_file", "github_repository_tree", "github_list_branches", "github_list_tags", "github_list_issues", "github_search_issues", "github_list_pull_requests", "github_search_pull_requests", "github_list_commits", "github_get_commit", "github_search_code", "github_read_issue", "github_read_pull_request"}
    assert {spec.name for spec in visible_tools(with_github)} == project_tools | github_tools
    assert {spec.name for spec in visible_tools(with_editor)} == project_tools | {"create_task", "update_project", "list_organization_members"} | github_tools
    assert {spec.name for spec in visible_tools(organization_owner)} == {"create_project", "create_invitation", "list_organization_members", "list_organization_tasks"}


def test_github_tool_arguments_include_agent_defaults_only():
    assert github_tools.normalize_tool_arguments("github_list_pull_requests", {}) == {"state": "open", "base": None, "head_branch": None}
    assert github_tools.normalize_tool_arguments("github_list_pull_requests", {"state": "all"}) == {"state": "all", "base": None, "head_branch": None}
    assert github_tools.normalize_tool_arguments("github_read_file", {}) == {"path": "", "ref": None, "start_line": 1, "max_lines": 250}
    assert github_tools.normalize_tool_arguments("github_repository_tree", {}) == {"path_prefix": "", "ref": None, "recursive": True, "offset": 0}
    assert github_tools.normalize_tool_arguments("github_list_branches", {}) == {}
