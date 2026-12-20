import logging
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Response, status

from app.api.errors import APIError
from app.schemas.analyses import (
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    AnalysisRequest,
    AnalysisResponse,
    ArtifactMetadataResponse,
)
from app.services.analysis_orchestration_service import create_analysis
from app.services.analysis_repository import AnalysisHistoryCursorError
from app.services.analysis_store import (
    AnalysisPersistenceError,
    get_analysis,
    get_failed_analysis,
    list_analysis_history,
    save_failed_analysis,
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
from app.services.object_storage import (
    ArtifactStorageError,
    StoredArtifact,
    create_object_storage,
)

router = APIRouter()
logger = logging.getLogger(__name__)


def _record_failure(
    analysis_id: UUID,
    *,
    error_code: str,
    message: str,
) -> None:
    try:
        save_failed_analysis(
            analysis_id,
            error_code=error_code,
            error_message=message,
        )
    except AnalysisPersistenceError:
        logger.exception(
            "Failed analysis %s could not be recorded in SQLite.", analysis_id
        )


def _load_analysis(analysis_id: UUID) -> AnalysisResponse:
    try:
        analysis = get_analysis(analysis_id)
        if analysis is not None:
            return analysis
        failed_analysis = get_failed_analysis(analysis_id)
    except AnalysisPersistenceError as error:
        raise APIError(503, "storage_unavailable", str(error)) from error

    if failed_analysis is not None:
        raise APIError(
            409,
            "analysis_failed",
            failed_analysis.error_message,
            metadata={
                "analysis_id": str(analysis_id),
                "failure_code": failed_analysis.error_code,
                "failed_at": failed_analysis.failed_at.isoformat(),
            },
        )
    raise APIError(
        404,
        "analysis_not_found",
        "Analysis was not found.",
        metadata={"analysis_id": str(analysis_id)},
    )


def _load_analysis_for_artifact(
    analysis_id: UUID,
    artifact_type: Literal["report", "export"],
) -> AnalysisResponse:
    try:
        return _load_analysis(analysis_id)
    except APIError as error:
        if error.code != "analysis_failed":
            raise
        raise APIError(
            409,
            f"{artifact_type}_unavailable",
            "Artifacts are available only for completed analyses.",
            metadata={"analysis_id": str(analysis_id)},
        ) from error


def _store_artifact(
    analysis: AnalysisResponse,
    artifact_type: str,
) -> tuple[bytes, StoredArtifact]:
    try:
        storage = create_object_storage()
        if artifact_type == "report":
            payload = generate_environmental_report(analysis)
            content_type = "application/pdf"
            extension = "pdf"
            local_download_reference = (
                f"/api/v1/analyses/{analysis.analysis_id}/report.pdf"
            )
        else:
            payload = analysis.model_dump_json(indent=2).encode("utf-8")
            content_type = "application/json"
            extension = "json"
            local_download_reference = (
                f"/api/v1/analyses/{analysis.analysis_id}/export.json"
            )
        stored = storage.put_bytes(
            key=f"analyses/{analysis.analysis_id}/{artifact_type}.{extension}",
            payload=payload,
            content_type=content_type,
            metadata={
                "analysis_id": str(analysis.analysis_id),
                "artifact_type": artifact_type,
            },
            local_download_reference=local_download_reference,
        )
    except ReportGenerationError as error:
        raise APIError(500, "report_generation_failed", str(error)) from error
    except ArtifactStorageError as error:
        raise APIError(503, "artifact_storage_unavailable", str(error)) from error
    return payload, stored


def _artifact_headers(stored: StoredArtifact) -> dict[str, str]:
    etag = stored.etag if stored.etag.startswith('"') else f'"{stored.etag}"'
    return {
        "ETag": etag,
        "X-Storage-Backend": stored.backend,
        "X-Object-Key": stored.key,
        "X-Download-Reference": stored.download_reference,
    }


@router.get(
    "/analyses/history",
    response_model=AnalysisHistoryResponse,
    tags=["analyses"],
)
def read_analysis_history(
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
) -> AnalysisHistoryResponse:
    try:
        page = list_analysis_history(limit=limit, cursor=cursor)
    except AnalysisHistoryCursorError as error:
        raise APIError(422, "invalid_history_cursor", str(error)) from error
    except AnalysisPersistenceError as error:
        raise APIError(503, "analysis_repository_unavailable", str(error)) from error
    return AnalysisHistoryResponse(
        analyses=[
            AnalysisHistoryItem(
                analysis_id=item.analysis_id,
                created_at=item.created_at,
                status=item.status,
                failure_code=item.failure_code,
            )
            for item in page.entries
        ],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/analyses",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["analyses"],
)
def post_analysis(request: AnalysisRequest) -> AnalysisResponse:
    analysis_id = uuid4()
    try:
        return create_analysis(request, analysis_id=analysis_id)
    except InsufficientSatelliteObservationsError as error:
        message = str(error)
        error_code = "insufficient_observations"
        _record_failure(analysis_id, error_code=error_code, message=message)
        raise APIError(
            422,
            error_code,
            message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error
    except EarthEngineUnavailableError as error:
        timed_out = error.reason == "timeout"
        error_code = "earth_engine_timeout" if timed_out else "earth_engine_unavailable"
        _record_failure(
            analysis_id,
            error_code=error_code,
            message=error.message,
        )
        raise APIError(
            504 if timed_out else 503,
            error_code,
            error.message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error
    except SatelliteRetrievalTimeoutError as error:
        message = str(error)
        error_code = "analysis_timeout"
        _record_failure(analysis_id, error_code=error_code, message=message)
        raise APIError(
            504,
            error_code,
            message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error
    except SatelliteRetrievalError as error:
        message = str(error)
        error_code = "analysis_failed"
        _record_failure(analysis_id, error_code=error_code, message=message)
        raise APIError(
            502,
            error_code,
            message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error
    except AnalysisPersistenceError as error:
        message = str(error)
        _record_failure(
            analysis_id,
            error_code="storage_unavailable",
            message=message,
        )
        raise APIError(
            503,
            "storage_unavailable",
            message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error
    except Exception as error:
        logger.exception("Analysis %s failed unexpectedly.", analysis_id)
        message = "The analysis could not be completed. Check backend logs for details."
        _record_failure(
            analysis_id,
            error_code="internal_error",
            message=message,
        )
        raise APIError(
            500,
            "analysis_internal_error",
            message,
            metadata={"analysis_id": str(analysis_id)},
        ) from error


@router.get(
    "/analyses/{analysis_id}",
    response_model=AnalysisResponse,
    tags=["analyses"],
)
def read_analysis(analysis_id: UUID) -> AnalysisResponse:
    return _load_analysis(analysis_id)


@router.get(
    "/analyses/{analysis_id}/report.pdf",
    response_class=Response,
    tags=["analyses"],
    responses={
        200: {"content": {"application/pdf": {}}},
        404: {"description": "Analysis was not found."},
        409: {"description": "A report is not available for this analysis."},
    },
)
def download_analysis_report(analysis_id: UUID) -> Response:
    analysis = _load_analysis_for_artifact(analysis_id, "report")
    report, stored = _store_artifact(analysis, "report")

    return Response(
        content=report,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="terrascope-environmental-report-{analysis_id}.pdf"'
            ),
            **_artifact_headers(stored),
        },
    )


@router.get(
    "/analyses/{analysis_id}/export.json",
    response_class=Response,
    tags=["analyses"],
    responses={
        200: {"content": {"application/json": {}}},
        404: {"description": "Analysis was not found."},
    },
)
def download_analysis_export(analysis_id: UUID) -> Response:
    analysis = _load_analysis_for_artifact(analysis_id, "export")
    export, stored = _store_artifact(analysis, "export")
    return Response(
        content=export,
        media_type="application/json",
        headers={
            "Content-Disposition": (
                f'attachment; filename="terrascope-analysis-{analysis_id}.json"'
            ),
            **_artifact_headers(stored),
        },
    )


@router.get(
    "/analyses/{analysis_id}/artifacts/{artifact_type}/metadata",
    response_model=ArtifactMetadataResponse,
    tags=["analyses"],
)
def read_artifact_metadata(
    analysis_id: UUID,
    artifact_type: Literal["report", "export"],
) -> ArtifactMetadataResponse:
    analysis = _load_analysis_for_artifact(analysis_id, artifact_type)
    _, stored = _store_artifact(analysis, artifact_type)
    return ArtifactMetadataResponse(**stored.model_dump())
