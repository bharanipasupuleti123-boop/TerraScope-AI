from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from app.schemas.analyses import AnalysisRequest, AnalysisResponse
from app.services.analysis_orchestration_service import create_analysis
from app.services.analysis_store import (
    AnalysisPersistenceError,
    get_analysis,
)
from app.services.earth_engine_service import EarthEngineUnavailableError
from app.services.report_service import (
    ReportGenerationError,
    generate_environmental_report,
)
from app.services.satellite_service import (
    InsufficientSatelliteObservationsError,
    SatelliteRetrievalError,
    SatelliteRetrievalTimeoutError,
)

router = APIRouter()


@router.post(
    "/analyses",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["analyses"],
)
def post_analysis(request: AnalysisRequest) -> AnalysisResponse:
    try:
        return create_analysis(request)
    except InsufficientSatelliteObservationsError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except EarthEngineUnavailableError as error:
        status_code = 504 if error.reason == "timeout" else 503
        raise HTTPException(status_code=status_code, detail=error.message) from error
    except SatelliteRetrievalTimeoutError as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except SatelliteRetrievalError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except AnalysisPersistenceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisResponse,
    tags=["analyses"],
)
def read_analysis(analysis_id: UUID) -> AnalysisResponse:
    try:
        analysis = get_analysis(analysis_id)
    except AnalysisPersistenceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis was not found.")
    return analysis


@router.get(
    "/analyses/{analysis_id}/report.pdf",
    response_class=Response,
    tags=["analyses"],
    responses={
        200: {"content": {"application/pdf": {}}},
        404: {"description": "Analysis was not found."},
    },
)
def download_analysis_report(analysis_id: UUID) -> Response:
    try:
        analysis = get_analysis(analysis_id)
    except AnalysisPersistenceError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis was not found.")

    try:
        report = generate_environmental_report(analysis)
    except ReportGenerationError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    return Response(
        content=report,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="terrawatch-environmental-report-{analysis_id}.pdf"'
            )
        },
    )
