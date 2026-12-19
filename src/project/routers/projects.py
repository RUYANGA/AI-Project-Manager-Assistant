"""REST endpoints for projects (classic CRUD, no AI involved)."""

from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from src.common.schemas import error_responses
from src.project.dependencies import ProjectServiceDep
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

ERRORS = error_responses(404, 409, d404="Project not found", d409="A project with this name already exists")


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED, responses=ERRORS)
def create_project(payload: ProjectCreate, service: ProjectServiceDep) -> ProjectRead:
    return service.create(payload)


@router.get("", response_model=ProjectList)
def list_projects(
    service: ProjectServiceDep,
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    owner: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ProjectList:
    return service.list(status=status_filter, owner=owner, offset=offset, limit=limit)


@router.get("/search", response_model=ProjectList)
def search_projects(
    service: ProjectServiceDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProjectList:
    return service.search(q, limit=limit)


@router.get("/statistics", response_model=ProjectStatistics)
def project_statistics(service: ProjectServiceDep) -> ProjectStatistics:
    return service.statistics()


@router.get("/{project_id}", response_model=ProjectRead, responses=ERRORS)
def get_project(project_id: int, service: ProjectServiceDep) -> ProjectRead:
    return service.get(project_id)


@router.patch("/{project_id}", response_model=ProjectRead, responses=ERRORS)
def update_project(project_id: int, payload: ProjectUpdate, service: ProjectServiceDep) -> ProjectRead:
    return service.update(project_id, payload)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**ERRORS, **error_responses(403, d403="Administrator access is required")},
)
def delete_project(project_id: int, service: ProjectServiceDep, admin: CurrentAdmin) -> Response:
    """Delete a project. Administrators only."""
    service.delete(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
