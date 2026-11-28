"""Health check and database readiness endpoints."""
from fastapi import APIRouter
from app.core.config import settings
from app.core.database import configured
from app.schemas.common import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Returns application status and database configuration state."""
    return HealthResponse(
        status="ok",
        configured_database=configured(),
        api_version=settings.version,
    )

