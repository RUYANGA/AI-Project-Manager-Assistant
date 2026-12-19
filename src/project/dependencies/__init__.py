"""FastAPI dependencies of the project module."""

from src.project.dependencies.services import ProjectServiceDep, get_project_service

__all__ = [
    "ProjectServiceDep",
    "get_project_service",
]
