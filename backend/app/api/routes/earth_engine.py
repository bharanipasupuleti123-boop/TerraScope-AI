from fastapi import APIRouter

from app.schemas.earth_engine import EarthEngineStatusResponse
from app.services.earth_engine_service import check_earth_engine_availability

router = APIRouter()


@router.get(
    "/earth-engine/status",
    response_model=EarthEngineStatusResponse,
    tags=["earth-engine"],
)
def earth_engine_status() -> EarthEngineStatusResponse:
    return check_earth_engine_availability()
