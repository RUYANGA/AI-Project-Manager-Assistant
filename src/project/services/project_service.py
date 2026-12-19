"""Business rules for projects. Both the REST API and the AI tools call this layer."""

from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.project.exceptions import ProjectAlreadyExistsError, ProjectNotFoundError
from src.project.interfaces import ProjectRepositoryInterface
from src.project.models import CLOSED_STATUSES, Project, ProjectPriority, ProjectStatus
from src.project.repositories import ProjectRepository
from src.project.schemas import (
    OverdueProject,
    ProjectCreate,
    ProjectList,
    ProjectRead,
    ProjectStatistics,
    ProjectUpdate,
)

DUE_SOON_DAYS = 14


class ProjectService:
    def __init__(
        self,
        db: Session,
        today: Callable[[], date] = date.today,
        repo: ProjectRepositoryInterface | None = None,
    ) -> None:
        self.repo: ProjectRepositoryInterface = repo or ProjectRepository(db)
        self.db = db
        self._today = today

    def today(self) -> date:
        """The service's notion of "today" (injectable for tests)."""
        return self._today()

    # ---------- helpers ----------

    def _to_read(self, project: Project) -> ProjectRead:
        read = ProjectRead.model_validate(project)
        read.is_overdue = project.overdue_on(self.today())
        return read

    def _get_or_404(self, project_id: int) -> Project:
        project = self.repo.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"No project with id {project_id}.")
        return project

    def _ensure_name_free(self, name: str, exclude_id: int | None = None) -> None:
        existing = self.repo.get_by_name(name)
        if existing is not None and existing.id != exclude_id:
            raise ProjectAlreadyExistsError(f"A project named '{existing.name}' already exists.")

    # ---------- commands ----------

    def create(self, data: ProjectCreate) -> ProjectRead:
        self._ensure_name_free(data.name)
        try:
            project = self.repo.add(Project(**data.model_dump()))
        except IntegrityError as exc:  # concurrent insert of the same name
            self.db.rollback()
            raise ProjectAlreadyExistsError(f"A project named '{data.name}' already exists.") from exc
        return self._to_read(project)

    def update(self, project_id: int, data: ProjectUpdate) -> ProjectRead:
        project = self._get_or_404(project_id)
        changes = data.model_dump(exclude_unset=True)
        if "name" in changes and changes["name"] is not None:
            self._ensure_name_free(changes["name"], exclude_id=project.id)
        # Fields that cannot be null are ignored when sent as null.
        nullable = {"description", "deadline"}
        changes = {k: v for k, v in changes.items() if v is not None or k in nullable}
        if changes.get("status") == ProjectStatus.COMPLETED and "progress" not in changes:
            changes["progress"] = 100
        try:
            project = self.repo.update(project, changes)
        except IntegrityError as exc:
            self.db.rollback()
            raise ProjectAlreadyExistsError("Another project already uses that name.") from exc
        return self._to_read(project)

    def delete(self, project_id: int) -> None:
        self.repo.delete(self._get_or_404(project_id))

    # ---------- queries ----------

    def get(self, project_id: int) -> ProjectRead:
        return self._to_read(self._get_or_404(project_id))

    def get_by_name(self, name: str) -> ProjectRead:
        project = self.repo.get_by_name(name)
        if project is None:
            raise ProjectNotFoundError(f"No project named '{name}'.")
        return self._to_read(project)

    def resolve_id(self, name: str) -> int:
        return self.get_by_name(name).id

    def list(
        self,
        *,
        status: ProjectStatus | None = None,
        owner: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectList:
        total, items = self.repo.list(status=status, owner=owner, offset=offset, limit=limit)
        return ProjectList(total=total, items=[self._to_read(p) for p in items])

    def search(self, query: str, limit: int = 20) -> ProjectList:
        items = self.repo.search(query, limit=limit)
        return ProjectList(total=len(items), items=[self._to_read(p) for p in items])

    def statistics(self) -> ProjectStatistics:
        today = self.today()
        projects = self.repo.all()

        status_counts = Counter(p.status.value for p in projects)
        priority_counts = Counter(p.priority.value for p in projects)

        dated = [(p, p.deadline) for p in projects if p.deadline is not None]
        overdue = sorted(
            (
                OverdueProject(
                    id=p.id,
                    name=p.name,
                    owner=p.owner,
                    deadline=deadline,
                    days_overdue=(today - deadline).days,
                )
                for p, deadline in dated
                if p.overdue_on(today)
            ),
            key=lambda o: o.days_overdue,
            reverse=True,
        )
        horizon = today + timedelta(days=DUE_SOON_DAYS)
        due_soon = [
            p
            for p, deadline in sorted(dated, key=lambda item: item[1])
            if today <= deadline <= horizon and p.status not in CLOSED_STATUSES
        ]
        return ProjectStatistics(
            total=len(projects),
            by_status={s.value: status_counts.get(s.value, 0) for s in ProjectStatus},
            by_priority={p.value: priority_counts.get(p.value, 0) for p in ProjectPriority},
            average_progress=round(sum(p.progress for p in projects) / len(projects), 1) if projects else 0.0,
            overdue_count=len(overdue),
            overdue=overdue,
            due_within_14_days=[self._to_read(p) for p in due_soon],
        )
