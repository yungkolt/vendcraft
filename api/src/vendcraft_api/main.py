"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from vendcraft_api import __version__
from vendcraft_api.config import get_settings
from vendcraft_api.diagnostics import router as diagnostics_router
from vendcraft_api.health import router as health_router


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Vendcraft API",
        version=__version__,
        summary="Guardrails for AI agents and operators that change Azure and Entra tenants.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
    app.include_router(health_router)
    app.include_router(diagnostics_router)
    return app


app = create_app()
