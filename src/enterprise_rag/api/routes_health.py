"""Health, readiness, and Prometheus metrics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from enterprise_rag.api.schemas import HealthResponse
from enterprise_rag.observability.metrics import SEARCH_BACKEND_AVAILABLE

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthResponse)
def healthz(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(status="ok", service=settings.service_name, search_backend_available=True)


@router.get("/readyz", response_model=HealthResponse)
def readyz(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    search_client = request.app.state.search_client
    available = search_client.is_available()
    SEARCH_BACKEND_AVAILABLE.set(1 if available else 0)
    return HealthResponse(
        status="ok" if available else "degraded",
        service=settings.service_name,
        search_backend_available=available,
    )


@router.get("/metrics")
def metrics_endpoint() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
