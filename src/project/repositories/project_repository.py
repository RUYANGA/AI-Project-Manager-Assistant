"""Data access for projects. The only layer that writes SQL."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.orm import Session

from src.project.models import Project, ProjectStatus


def _owned_by(owner: str) -> ColumnElement[bool]:
    """Case-insensitive exact match on the owner."""
    return func.lower(Project.owner) == owner.strip().lower()


class ProjectRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, project_id: int) -> Project | None:
        return self.db.get(Project, project_id)

    def get_by_name(self, name: str, owner: str | None = None) -> Project | None:
        """Case-insensitive exact match on name."""
        stmt = select(Project).where(func.lower(Project.name) == name.strip().lower())
        if owner is not None:
            stmt = stmt.where(_owned_by(owner))
        return self.db.scalars(stmt).first()

    def list(
        self,
        *,
        status: ProjectStatus | None = None,
        owner: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> tuple[int, Sequence[Project]]:
        stmt = select(Project)
        if status is not None:
            stmt = stmt.where(Project.status == status)
        if owner:
            stmt = stmt.where(_owned_by(owner))

        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.db.scalars(
            stmt.order_by(Project.deadline.is_(None), Project.deadline, Project.name)
            .offset(offset)
            .limit(limit)
        ).all()
        return total, items

    def search(self, query: str, limit: int = 20, owner: str | None = None) -> Sequence[Project]:
        pattern = f"%{query.strip().lower()}%"
        stmt = (
            select(Project)
            .where(
                or_(
                    func.lower(Project.name).like(pattern),
                    func.lower(Project.description).like(pattern),
                    func.lower(Project.owner).like(pattern),
                )
            )
            .order_by(Project.name)
            .limit(limit)
        )
        if owner is not None:
            stmt = stmt.where(_owned_by(owner))
        return self.db.scalars(stmt).all()

    def all(self, owner: str | None = None) -> Sequence[Project]:
        stmt = select(Project)
        if owner is not None:
            stmt = stmt.where(_owned_by(owner))
        return self.db.scalars(stmt).all()

    def add(self, project: Project) -> Project:
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def update(self, project: Project, changes: dict[str, Any]) -> Project:
        for field, value in changes.items():
            setattr(project, field, value)
        self.db.commit()
        self.db.refresh(project)
        return project

    def delete(self, project: Project) -> None:
        self.db.delete(project)
        self.db.commit()

    def rename_owner(self, old: str, new: str) -> int:
        """Moves every project of `old` to `new`; returns how many were moved."""
        result = self.db.execute(update(Project).where(_owned_by(old)).values(owner=new))
        self.db.commit()
        return int(getattr(result, "rowcount", 0) or 0)
