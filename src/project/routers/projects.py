"""REST endpoints for projects (classic CRUD, no AI involved).

Members only see and change their own projects; administrators see all of them.
"""

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from src.common.schemas import error_responses
from src.project.dependencies import VisibleProjectServiceDep
from src.project.models import ProjectStatus
from src.project.schemas import (
    ProjectCreate,
    ProjectList,
    ProjectRead,
    ProjectStatistics,
    ProjectUpdate,
)
from src.user.dependencies import CurrentAdmin

router = APIRouter(prefix="/projects", tags=["Projects"])

ERRORS = error_responses(
    404, 409, d404="Project not found (or not yours)", d409="A project with this name already exists"
)
CREATE_ERRORS = {
    **ERRORS,
    **error_responses(403, d403="Only administrators can create a project for someone else"),
}
UPDATE_ERRORS = {**ERRORS, **error_responses(403, d403="Only administrators can change the owner")}


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED, responses=CREATE_ERRORS)
def create_project(payload: ProjectCreate, service: VisibleProjectServiceDep) -> ProjectRead:
    """Create a project. It is owned by you unless an administrator names another owner."""
    return service.create(payload)


@router.get("", response_model=ProjectList)
def list_projects(
    service: VisibleProjectServiceDep,
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    owner: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ProjectList:
    return service.list(status=status_filter, owner=owner, offset=offset, limit=limit)


@router.get("/search", response_model=ProjectList)
def search_projects(
    service: VisibleProjectServiceDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProjectList:
    return service.search(q, limit=limit)


@router.get("/statistics", response_model=ProjectStatistics)
def project_statistics(service: VisibleProjectServiceDep) -> ProjectStatistics:
    return service.statistics()


@router.get("/{project_id}", response_model=ProjectRead, responses=ERRORS)
def get_project(project_id: int, service: VisibleProjectServiceDep) -> ProjectRead:
    return service.get(project_id)


@router.patch("/{project_id}", response_model=ProjectRead, responses=UPDATE_ERRORS)
def update_project(project_id: int, payload: ProjectUpdate, service: VisibleProjectServiceDep) -> ProjectRead:
    return service.update(project_id, payload)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**ERRORS, **error_responses(403, d403="Administrator access is required")},
)
def delete_project(project_id: int, service: VisibleProjectServiceDep, admin: CurrentAdmin) -> Response:
    """Delete a project. Administrators only."""
    service.delete(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
