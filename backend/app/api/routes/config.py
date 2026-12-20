from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.public_config import PublicConfigResponse

router = APIRouter()


@router.get("/config", response_model=PublicConfigResponse, tags=["config"])
def public_config() -> PublicConfigResponse:
    return PublicConfigResponse(
        max_aoi_area_square_km=get_settings().max_aoi_area_square_km
    )
