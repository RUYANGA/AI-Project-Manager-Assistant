"""FastAPI wiring for the project module."""

from typing import Annotated

from fastapi import Depends

from src.core.dependencies import DbSession
from src.project.services import ProjectService


def get_project_service(db: DbSession) -> ProjectService:
    return ProjectService(db)


ProjectServiceDep = Annotated[ProjectService, Depends(get_project_service)]
