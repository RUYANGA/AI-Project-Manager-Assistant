"""The functions the AI is allowed to call.

Each tool has a Pydantic model for its arguments. That one model is used twice:
  1. to generate the JSON schema the LLM sees, and
  2. to validate the arguments the LLM sends back before any code runs.

The AI never touches the database. It can only ask for a tool from this
allow-list, and the tool calls the same ProjectService the REST API uses.
Deleting projects is deliberately NOT exposed to the AI, and the AI has no access
at all to user accounts: ToolRegistry refuses any tool that would touch them.

Project tools need a signed-in user (`requires_sign_in`): guests get a clear error the
AI passes on. Each tool works on the requester's view of the projects (their own, or
all of them for an administrator), and a project the AI creates is always owned by
the requester: the owner is never taken from the model.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.common.exceptions import AppError, AuthenticationError
from src.common.schemas import Requester
from src.project.models import ProjectStatus
from src.project.schemas import ProjectCreate, ProjectDetails, ProjectUpdate
from src.project.services import ProjectService, ProjectViewer

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------- argument models


class ListProjectsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ProjectStatus | None = Field(default=None, description="Only return projects with this status.")
    owner: str | None = Field(
        default=None,
        description="Administrators only: return projects whose owner is exactly this value, "
        "as shown on projects. Leave empty otherwise.",
    )


class GetProjectArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, description="Exact project name (case-insensitive).")


class UpdateProjectArgs(ProjectUpdate):
    project_name: str = Field(min_length=1, description="Current name of the project to update.")


class SearchProjectsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        min_length=1, description="Text to look for in project names, descriptions and owners."
    )


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


SIGN_IN_REQUIRED = (
    "Sign-in required: only signed-in users can see or manage projects. Ask the user to "
    "sign in, or create an account, and then try again."
)


@dataclass(frozen=True)
class ToolContext:
    """What a tool can use: the project service and who is asking (None for a guest)."""

    service: ProjectService
    requester: Requester | None = None

    @classmethod
    def build(cls, service: ProjectService, requester: Requester | None) -> ToolContext:
        """Limits the service to what the requester may see; guests get no projects at all."""
        if requester is None:
            return cls(service, None)
        viewer = ProjectViewer(owner=requester.email, is_admin=requester.is_admin)
        return cls(service.visible_to(viewer), requester)

    def signed_in(self) -> Requester:
        if self.requester is None:  # the registry checks this first; kept as a safety net
            raise AuthenticationError(SIGN_IN_REQUIRED)
        return self.requester


# ---------------------------------------------------------------- handlers


def _create_project(ctx: ToolContext, args: ProjectDetails) -> Any:
    ctx.signed_in()
    # No owner: the service makes the requester the owner.
    return ctx.service.create(ProjectCreate(**args.model_dump())).model_dump(mode="json")


def _list_projects(ctx: ToolContext, args: ListProjectsArgs) -> Any:
    # Members only ever see their own projects, so an owner filter can only hide them
    # (models tend to filter by the user's name, while owners are stored differently).
    is_admin = ctx.requester is not None and ctx.requester.is_admin
    owner = args.owner if is_admin else None
    return ctx.service.list(status=args.status, owner=owner).model_dump(mode="json")


def _get_project(ctx: ToolContext, args: GetProjectArgs) -> Any:
    return ctx.service.get_by_name(args.name).model_dump(mode="json")


def _update_project(ctx: ToolContext, args: UpdateProjectArgs) -> Any:
    project_id = ctx.service.resolve_id(args.project_name)
    changes = ProjectUpdate(**args.model_dump(exclude_unset=True, exclude={"project_name"}))
    return ctx.service.update(project_id, changes).model_dump(mode="json")


def _search_projects(ctx: ToolContext, args: SearchProjectsArgs) -> Any:
    return ctx.service.search(args.query).model_dump(mode="json")


def _project_statistics(ctx: ToolContext, _: NoArgs) -> Any:
    return ctx.service.statistics().model_dump(mode="json")


# ---------------------------------------------------------------- registry


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[ToolContext, Any], Any]
    requires_sign_in: bool = False

    def definition(self) -> dict[str, Any]:
        """OpenAI/Groq-compatible tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": to_llm_schema(self.args_model),
            },
        }


@dataclass
class ToolResult:
    name: str
    arguments: dict[str, Any]
    result: Any
    ok: bool

    def to_message_content(self) -> str:
        return json.dumps(self.result, default=str)


#: Words that may never appear in an AI tool's name. Deletion of anything, and any
#: action on user accounts or credentials, must go through the authenticated REST API.
FORBIDDEN_TOOL_WORDS = ("delete", "remove", "user", "account", "auth", "password", "otp", "token", "login")


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        for tool in tools:
            name = tool.name.lower()
            blocked = [w for w in FORBIDDEN_TOOL_WORDS if w in name]
            if blocked:
                raise ValueError(f"Tool '{tool.name}' is not allowed for the AI (matches {blocked}).")
        self._tools = {t.name: t for t in tools}

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def definitions(self) -> list[dict[str, Any]]:
        return [t.definition() for t in self._tools.values()]

    def execute(
        self,
        name: str,
        raw_arguments: str | None,
        service: ProjectService,
        requester: Requester | None = None,
    ) -> ToolResult:
        """Run one tool call safely. Never raises: errors go back to the LLM as data."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(
                name, {}, {"error": f"Unknown function '{name}'. Allowed: {self.names}"}, ok=False
            )

        try:
            arguments = json.loads(raw_arguments or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be a JSON object")
        except ValueError as exc:
            return ToolResult(name, {}, {"error": f"Arguments are not valid JSON: {exc}"}, ok=False)

        if tool.requires_sign_in and requester is None:
            return ToolResult(
                name, arguments, {"error": SIGN_IN_REQUIRED, "code": "sign_in_required"}, ok=False
            )

        try:
            args = tool.args_model.model_validate(arguments)
        except ValidationError as exc:
            details = [
                {"field": ".".join(str(p) for p in e["loc"]) or None, "problem": e["msg"]}
                for e in exc.errors()
            ]
            return ToolResult(name, arguments, {"error": "Invalid arguments.", "details": details}, ok=False)

        try:
            result = tool.handler(ToolContext.build(service, requester), args)
        except AppError as exc:
            return ToolResult(name, arguments, {"error": exc.message}, ok=False)
        except Exception:  # never leak internals to the model or the user
            logger.exception("Tool %s failed", name)
            return ToolResult(
                name, arguments, {"error": "Internal error while running this function."}, ok=False
            )

        logger.info(
            "Tool %s ran with %s for %s",
            name,
            arguments,
            f"user {requester.user_id}" if requester else "a guest",
        )
        return ToolResult(name, arguments, result, ok=True)


PROJECT_TOOLS = ToolRegistry(
    [
        Tool(
            "create_project",
            "Create a new project. Names must be unique. The signed-in person becomes the owner "
            "automatically, so never ask for or send an owner.",
            ProjectDetails,
            _create_project,
            requires_sign_in=True,
        ),
        Tool(
            "list_projects",
            "List the projects the user can see, optionally filtered by status.",
            ListProjectsArgs,
            _list_projects,
            requires_sign_in=True,
        ),
        Tool(
            "get_project",
            "Get every detail of one project by its name.",
            GetProjectArgs,
            _get_project,
            requires_sign_in=True,
        ),
        Tool(
            "update_project",
            "Change fields of an existing project, found by its current name. "
            "Only send the fields to change.",
            UpdateProjectArgs,
            _update_project,
            requires_sign_in=True,
        ),
        Tool(
            "search_projects",
            "Find projects whose name, description or owner contains some text.",
            SearchProjectsArgs,
            _search_projects,
            requires_sign_in=True,
        ),
        Tool(
            "project_statistics",
            "Portfolio overview: counts by status and priority, average progress, "
            "overdue projects and projects due in the next 14 days.",
            NoArgs,
            _project_statistics,
            requires_sign_in=True,
        ),
    ]
)


# ---------------------------------------------------------------- schema helpers


def _allow_null(schema: dict[str, Any]) -> None:
    """Optional field: models often send null for "no value", so accept it."""
    if isinstance(schema.get("type"), str):
        schema["type"] = [schema["type"], "null"]
    if "enum" in schema and None not in schema["enum"]:
        schema["enum"] = [*schema["enum"], None]


def to_llm_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Turn a Pydantic JSON schema into a compact, self-contained one for the LLM.

    Inlines $ref/$defs, drops titles, and turns `X | None` into a nullable `X`
    (`"type": ["string", "null"]`); optional fields are also left out of `required`.
    """
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = defs[node["$ref"].split("/")[-1]]
            merged = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
            return clean(merged)
        if "anyOf" in node:
            options = [o for o in node["anyOf"] if o.get("type") != "null"]
            if len(options) == 1:
                rest = {k: v for k, v in node.items() if k != "anyOf"}
                collapsed: dict[str, Any] = clean({**options[0], **rest})
                if len(options) < len(node["anyOf"]):
                    _allow_null(collapsed)
                return collapsed
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "title":
                continue
            if key == "default" and value is None:
                continue
            if key == "properties":
                out[key] = {name: clean(schema) for name, schema in value.items()}
            else:
                out[key] = clean(value)
        return out

    schema: dict[str, Any] = clean(raw)
    schema.setdefault("properties", {})
    schema["type"] = "object"
    return schema
