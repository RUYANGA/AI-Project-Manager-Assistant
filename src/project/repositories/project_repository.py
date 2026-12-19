"""Data access for projects. The only layer that writes SQL."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.project.models import Project, ProjectStatus


class ProjectRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, project_id: int) -> Project | None:
        return self.db.get(Project, project_id)

    def get_by_name(self, name: str) -> Project | None:
        """Case-insensitive exact match on name."""
        stmt = select(Project).where(func.lower(Project.name) == name.strip().lower())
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
            stmt = stmt.where(func.lower(Project.owner) == owner.strip().lower())

        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.db.scalars(
            stmt.order_by(Project.deadline.is_(None), Project.deadline, Project.name)
            .offset(offset)
            .limit(limit)
        ).all()
        return total, items

    def search(self, query: str, limit: int = 20) -> Sequence[Project]:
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
        return self.db.scalars(stmt).all()

    def all(self) -> Sequence[Project]:
        return self.db.scalars(select(Project)).all()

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
