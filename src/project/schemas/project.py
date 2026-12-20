"""Pydantic schemas for projects: the API contract and the AI tools' arguments."""

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.project.models import ProjectPriority, ProjectStatus

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
OwnerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Progress = Annotated[int, Field(ge=0, le=100, description="Completion percentage, 0-100.")]


class ProjectDetails(BaseModel):
    """Everything about a new project except who owns it."""

    model_config = ConfigDict(extra="forbid")

    name: ProjectName = Field(description="Unique project name.")
    description: str | None = Field(default=None, max_length=2000, description="What the project is about.")
    status: ProjectStatus = Field(default=ProjectStatus.PLANNED, description="Current status.")
    priority: ProjectPriority = Field(default=ProjectPriority.MEDIUM, description="Priority level.")
    progress: Progress = 0
    deadline: date | None = Field(default=None, description="Deadline in YYYY-MM-DD format.")


class ProjectCreate(ProjectDetails):
    owner: OwnerName | None = Field(
        default=None,
        description="Email of the account that owns the project. Defaults to you; "
        "only administrators can choose someone else.",
    )


class ProjectUpdate(BaseModel):
    """Partial update: only the fields that are sent are changed."""

    model_config = ConfigDict(extra="forbid")

    name: ProjectName | None = Field(default=None, description="New unique project name.")
    owner: OwnerName | None = Field(default=None, description="New owner. Only administrators can change it.")
    description: str | None = Field(default=None, max_length=2000, description="New description.")
    status: ProjectStatus | None = Field(default=None, description="New status.")
    priority: ProjectPriority | None = Field(default=None, description="New priority.")
    progress: Progress | None = None
    deadline: date | None = Field(default=None, description="New deadline in YYYY-MM-DD format.")


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    owner: str
    description: str | None
    status: ProjectStatus
    priority: ProjectPriority
    progress: int
    deadline: date | None
    is_overdue: bool = False
    created_at: datetime
    updated_at: datetime


class ProjectList(BaseModel):
    total: int
    items: list[ProjectRead]


class OverdueProject(BaseModel):
    id: int
    name: str
    owner: str
    deadline: date
    days_overdue: int


class ProjectStatistics(BaseModel):
    total: int
    by_status: dict[str, int]
    by_priority: dict[str, int]
    average_progress: float
    overdue_count: int
    overdue: list[OverdueProject]
    due_within_14_days: list[ProjectRead]
