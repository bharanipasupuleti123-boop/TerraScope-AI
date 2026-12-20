from fastapi import APIRouter

from app.api.errors import APIError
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
        raise APIError(422, "insufficient_observations", str(error)) from error
    except EarthEngineUnavailableError as error:
        timed_out = error.reason == "timeout"
        raise APIError(
            504 if timed_out else 503,
            "earth_engine_timeout" if timed_out else "earth_engine_unavailable",
            error.message,
        ) from error
    except SatelliteRetrievalTimeoutError as error:
        raise APIError(504, "satellite_retrieval_timeout", str(error)) from error
    except SatelliteRetrievalError as error:
        raise APIError(502, "satellite_retrieval_failed", str(error)) from error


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
        timed_out = error.reason == "timeout"
        raise APIError(
            504 if timed_out else 503,
            "earth_engine_timeout" if timed_out else "earth_engine_unavailable",
            error.message,
        ) from error
    except LandCoverTransitionTimeoutError as error:
        raise APIError(504, "transition_analysis_timeout", str(error)) from error
    except LandCoverTransitionAnalysisError as error:
        raise APIError(502, "transition_analysis_failed", str(error)) from error
