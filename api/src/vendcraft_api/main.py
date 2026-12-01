"""FastAPI application factory."""

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from vendcraft_api import __version__
from vendcraft_api.config import get_settings
from vendcraft_api.diagnostics import router as diagnostics_router
from vendcraft_api.domain.states import IllegalTransitionError
from vendcraft_api.health import router as health_router
from vendcraft_api.routes.findings import router as findings_router
from vendcraft_api.routes.orders import router as orders_router
from vendcraft_api.routes.products import router as products_router
from vendcraft_api.routes.tenants import router as tenants_router
from vendcraft_api.services.findings import AcceptedRiskError, FindingNotFoundError
from vendcraft_api.services.orders import OrderNotFoundError


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status_code)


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
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "Last-Event-ID",
            "X-Vendcraft-User",
            "X-Vendcraft-Roles",
            "X-Vendcraft-Client",
        ],
    )

    @app.exception_handler(IllegalTransitionError)
    def _illegal_transition(_: Request, exc: IllegalTransitionError) -> JSONResponse:
        # The request was valid, but the resource isn't in a state that allows it.
        return _error(status.HTTP_409_CONFLICT, str(exc))

    @app.exception_handler(AcceptedRiskError)
    def _accepted_risk(_: Request, exc: AcceptedRiskError) -> JSONResponse:
        return _error(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))

    @app.exception_handler(OrderNotFoundError)
    @app.exception_handler(FindingNotFoundError)
    def _not_found(_: Request, exc: LookupError) -> JSONResponse:
        return _error(status.HTTP_404_NOT_FOUND, "not found")

    app.include_router(health_router)
    app.include_router(diagnostics_router)
    app.include_router(tenants_router)
    app.include_router(products_router)
    app.include_router(findings_router)
    app.include_router(orders_router)
    return app


app = create_app()
