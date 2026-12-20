"""FastAPI dependencies of the project module."""

from src.project.dependencies.services import (
    ProjectServiceDep,
    VisibleProjectServiceDep,
    get_project_service,
    get_visible_project_service,
)

__all__ = [
    "ProjectServiceDep",
    "VisibleProjectServiceDep",
    "get_project_service",
    "get_visible_project_service",
]
