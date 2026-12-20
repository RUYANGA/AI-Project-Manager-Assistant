"""Contracts for the project module. The service depends on these, not on a specific database."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from src.project.models import Project, ProjectStatus


@runtime_checkable
class ProjectRepositoryInterface(Protocol):
    def get(self, project_id: int) -> Project | None: ...

    def get_by_name(self, name: str, owner: str | None = None) -> Project | None: ...

    def list(
        self,
        *,
        status: ProjectStatus | None = None,
        owner: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> tuple[int, Sequence[Project]]: ...

    def search(self, query: str, limit: int = 20, owner: str | None = None) -> Sequence[Project]: ...

    def all(self, owner: str | None = None) -> Sequence[Project]: ...

    def add(self, project: Project) -> Project: ...

    def update(self, project: Project, changes: dict[str, Any]) -> Project: ...

    def delete(self, project: Project) -> None: ...

    def rename_owner(self, old: str, new: str) -> int: ...
