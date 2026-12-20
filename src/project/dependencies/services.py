"""FastAPI wiring for the project module."""

from typing import Annotated

from fastapi import Depends

from src.core.dependencies import DbSession
from src.project.services import ProjectService, ProjectViewer
from src.user.dependencies import CurrentUser


def get_project_service(db: DbSession) -> ProjectService:
    """The unrestricted service. Endpoints use `VisibleProjectServiceDep` instead."""
    return ProjectService(db)


ProjectServiceDep = Annotated[ProjectService, Depends(get_project_service)]


def get_visible_project_service(service: ProjectServiceDep, user: CurrentUser) -> ProjectService:
    """The service limited to the signed-in user: their own projects, or all for an admin."""
    return service.visible_to(ProjectViewer(owner=user.email, is_admin=user.is_admin))


VisibleProjectServiceDep = Annotated[ProjectService, Depends(get_visible_project_service)]
