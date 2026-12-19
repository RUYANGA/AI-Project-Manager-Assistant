"""Liveness/readiness check."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.core.dependencies import DbSession, SettingsDep

router = APIRouter(tags=["Health"])


@router.get("/health")
def health(db: DbSession, settings: SettingsDep) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"

    llm_configured = bool(settings.groq_api_key and settings.groq_api_key.get_secret_value())
    healthy = database == "ok"
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "ok" if healthy else "degraded",
            "version": settings.app_version,
            "database": database,
            "llm_configured": llm_configured,
        },
    )
