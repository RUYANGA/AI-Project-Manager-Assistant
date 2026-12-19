"""Errors about projects."""

from src.common.exceptions import ConflictError, NotFoundError


class ProjectNotFoundError(NotFoundError):
    code = "project_not_found"


class ProjectAlreadyExistsError(ConflictError):
    code = "project_already_exists"
