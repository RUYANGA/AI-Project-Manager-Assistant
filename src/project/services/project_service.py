"""Business rules for projects. Both the REST API and the AI tools call this layer.

Access rules (applied here, so the REST API and the AI follow the same ones):
- Members see and change only their own projects. Anyone else's project behaves as if it
  did not exist (404), so its existence is not revealed.
- Administrators see and change every project.
- A project's owner is the email address of the account that owns it. A new project is
  owned by its creator unless an administrator names another owner, and only
  administrators can change an owner.
"""

from __future__ import annotations

import difflib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.common.exceptions import PermissionDeniedError, UnprocessableError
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

#: Longest owner the projects table can store.
OWNER_MAX_LENGTH = 80


@dataclass(frozen=True, slots=True)
class ProjectViewer:
    """Who is using the service: the owner value of their projects, and their role."""

    owner: str
    is_admin: bool = False


class ProjectService:
    def __init__(
        self,
        db: Session,
        today: Callable[[], date] = date.today,
        repo: ProjectRepositoryInterface | None = None,
        viewer: ProjectViewer | None = None,
    ) -> None:
        self.repo: ProjectRepositoryInterface = repo or ProjectRepository(db)
        self.db = db
        self._today = today
        #: None means unrestricted (internal use: scripts, seeding, tests).
        self.viewer = viewer

    def today(self) -> date:
        """The service's notion of "today" (injectable for tests)."""
        return self._today()

    def visible_to(self, viewer: ProjectViewer) -> ProjectService:
        """The same service, limited to what `viewer` is allowed to see and change."""
        return ProjectService(self.db, self._today, self.repo, viewer)

    @property
    def _scope(self) -> str | None:
        """The only owner whose projects are visible, or None when every project is."""
        if self.viewer is None or self.viewer.is_admin:
            return None
        return self.viewer.owner

    def _same_owner(self, a: str, b: str) -> bool:
        return a.strip().lower() == b.strip().lower()

    # ---------- helpers ----------

    def _to_read(self, project: Project) -> ProjectRead:
        read = ProjectRead.model_validate(project)
        read.is_overdue = project.overdue_on(self.today())
        return read

    def _get_or_404(self, project_id: int) -> Project:
        project = self.repo.get(project_id)
        scope = self._scope
        if project is None or (scope is not None and not self._same_owner(project.owner, scope)):
            raise ProjectNotFoundError(f"No project with id {project_id}.")
        return project

    def _owner_for_new_project(self, requested: str | None) -> str:
        if self.viewer is None:
            if requested is None:
                raise UnprocessableError("A project needs an owner.")
            return requested
        if requested is None or self._same_owner(requested, self.viewer.owner):
            owner = self.viewer.owner
        elif self.viewer.is_admin:
            owner = requested
        else:
            raise PermissionDeniedError(
                "You can only create projects that you own. "
                "Ask an administrator to create a project for someone else."
            )
        if len(owner) > OWNER_MAX_LENGTH:
            raise UnprocessableError(
                f"The owner must be at most {OWNER_MAX_LENGTH} characters. "
                "Ask an administrator to assign this project."
            )
        return owner

    def _ensure_name_free(self, name: str, exclude_id: int | None = None) -> None:
        existing = self.repo.get_by_name(name)
        if existing is not None and existing.id != exclude_id:
            raise ProjectAlreadyExistsError(f"A project named '{existing.name}' already exists.")

    # ---------- commands ----------

    def create(self, data: ProjectCreate) -> ProjectRead:
        owner = self._owner_for_new_project(data.owner)
        self._ensure_name_free(data.name)
        try:
            project = self.repo.add(Project(**data.model_dump(exclude={"owner"}), owner=owner))
        except IntegrityError as exc:  # concurrent insert of the same name
            self.db.rollback()
            raise ProjectAlreadyExistsError(f"A project named '{data.name}' already exists.") from exc
        return self._to_read(project)

    def update(self, project_id: int, data: ProjectUpdate) -> ProjectRead:
        project = self._get_or_404(project_id)
        changes = data.model_dump(exclude_unset=True)
        new_owner = changes.get("owner")
        if (
            new_owner is not None
            and not self._same_owner(new_owner, project.owner)
            and self._scope is not None
        ):
            raise PermissionDeniedError("Only administrators can change a project's owner.")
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
        project = self.repo.get_by_name(name, owner=self._scope)
        if project is None:
            message = f"No project named '{name}'."
            suggestions = self.similar_names(name)
            if suggestions:
                message += " Did you mean: " + ", ".join(f"'{s}'" for s in suggestions) + "?"
            raise ProjectNotFoundError(message)
        return self._to_read(project)

    def similar_names(self, name: str, limit: int = 3) -> list[str]:
        """Names of visible projects close to `name` (typos, partial names), best first."""
        wanted = " ".join(name.lower().split())
        if not wanted:
            return []
        names = {p.name.lower(): p.name for p in self.repo.all(owner=self._scope)}
        containing = [n for n in names if wanted in n]
        close = difflib.get_close_matches(wanted, list(names), n=limit, cutoff=0.6)
        ordered = list(dict.fromkeys([*close, *sorted(containing)]))
        return [names[n] for n in ordered[:limit]]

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
        scope = self._scope
        if scope is not None:
            if owner and not self._same_owner(owner, scope):
                return ProjectList(total=0, items=[])
            owner = scope
        total, items = self.repo.list(status=status, owner=owner, offset=offset, limit=limit)
        return ProjectList(total=total, items=[self._to_read(p) for p in items])

    def search(self, query: str, limit: int = 20) -> ProjectList:
        items = self.repo.search(query, limit=limit, owner=self._scope)
        return ProjectList(total=len(items), items=[self._to_read(p) for p in items])

    def statistics(self) -> ProjectStatistics:
        today = self.today()
        projects = self.repo.all(owner=self._scope)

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

    # ---------- account changes ----------

    def rename_owner(self, old: str, new: str) -> int:
        """Moves projects to an account's new owner value (e.g. after an email change)."""
        if self._same_owner(old, new):
            return 0
        return self.repo.rename_owner(old, new)
