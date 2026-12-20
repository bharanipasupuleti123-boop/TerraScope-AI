from fastapi import APIRouter

from app.api.errors import APIError
from app.core.config import get_settings
from app.schemas.health import HealthResponse
from app.services.analysis_store import AnalysisPersistenceError, check_analysis_store

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    settings = get_settings()
    try:
        check_analysis_store()
    except AnalysisPersistenceError as error:
        raise APIError(
            503,
            "storage_unavailable",
            error.args[0],
        ) from error
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        analysis_store="available",
    )
