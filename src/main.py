"""Application entry point.

Run locally:
    uvicorn src.main:app --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.router import api_router
from src.common.exceptions import register_exception_handlers
from src.core.config import get_settings
from src.core.logging import configure_logging
from src.core.request_context import REQUEST_ID_HEADER, RequestIDMiddleware
from src.db.session import SessionLocal, init_db
from src.user.services.bootstrap import ensure_initial_admin


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    # New deployments: create the first admin from INITIAL_ADMIN_* if it does not exist yet.
    with SessionLocal() as db:
        ensure_initial_admin(db, get_settings())
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "A project manager assistant. The AI answers questions by calling approved "
            "Python functions that read and write a real database (tool calling)."
        ),
        debug=settings.debug,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, "X-Conversation-ID", "Retry-After"],
    )
    app.add_middleware(RequestIDMiddleware)  # outermost: every response gets an X-Request-ID
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
