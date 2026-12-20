"""Puts every module's router together under /api/v1."""

from fastapi import APIRouter, Depends

from src.ai.routers import router as ai_router
from src.api.health import router as health_router
from src.common.schemas import error_responses
from src.project.routers import router as project_router
from src.user.dependencies import get_current_user, identify_requester
from src.user.routers.admin import router as admin_users_router
from src.user.routers.auth import router as auth_router

AUTH_ERRORS = error_responses(401, 422)

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router, responses=error_responses(422))
# The AI assistant is public: no login needed. When a valid token is sent, the
# assistant knows who is asking (projects it creates are owned by them).
api_router.include_router(
    ai_router, dependencies=[Depends(identify_requester)], responses=error_responses(401, 422)
)
# The project REST endpoints require a signed-in user.
api_router.include_router(project_router, dependencies=[Depends(get_current_user)], responses=AUTH_ERRORS)
# User management: administrators only (checked inside each endpoint).
api_router.include_router(admin_users_router, responses=AUTH_ERRORS)
