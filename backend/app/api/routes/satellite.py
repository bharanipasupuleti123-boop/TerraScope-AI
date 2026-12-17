from fastapi import APIRouter, HTTPException

from app.schemas.analysis import SatelliteRetrievalRequest
from app.schemas.land_cover_transitions import (
    DynamicWorldTransitionRequest,
    DynamicWorldTransitionResponse,
)
from app.schemas.satellite import SatelliteComparisonResponse
from app.services.earth_engine_service import EarthEngineUnavailableError
from app.services.land_cover_transition_service import (
    LandCoverTransitionAnalysisError,
    LandCoverTransitionTimeoutError,
    retrieve_dynamic_world_transition_analysis,
)
from app.services.satellite_service import (
    InsufficientSatelliteObservationsError,
    SatelliteRetrievalError,
    SatelliteRetrievalTimeoutError,
    retrieve_sentinel2_comparison,
)

router = APIRouter()


@router.post(
    "/satellite/sentinel-2/retrieve",
    response_model=SatelliteComparisonResponse,
    tags=["satellite"],
)
def retrieve_sentinel2(
    request: SatelliteRetrievalRequest,
) -> SatelliteComparisonResponse:
    try:
        return retrieve_sentinel2_comparison(request)
    except InsufficientSatelliteObservationsError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except EarthEngineUnavailableError as error:
        status_code = 504 if error.reason == "timeout" else 503
        raise HTTPException(status_code=status_code, detail=error.message) from error
    except SatelliteRetrievalTimeoutError as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except SatelliteRetrievalError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post(
    "/satellite/dynamic-world/transitions",
    response_model=DynamicWorldTransitionResponse,
    tags=["satellite"],
)
def retrieve_dynamic_world_transitions(
    request: DynamicWorldTransitionRequest,
) -> DynamicWorldTransitionResponse:
    try:
        return retrieve_dynamic_world_transition_analysis(request)
    except EarthEngineUnavailableError as error:
        status_code = 504 if error.reason == "timeout" else 503
        raise HTTPException(status_code=status_code, detail=error.message) from error
    except LandCoverTransitionTimeoutError as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except LandCoverTransitionAnalysisError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
