"""Configuration-based facade for local and AWS analysis repositories."""

from uuid import UUID

from app.core.config import get_settings
from app.schemas.analyses import AnalysisResponse
from app.services.analysis_repository import (
    AnalysisRepository,
    AnalysisHistoryPage,
    AnalysisPersistenceError,
    FailedAnalysis,
)
from app.services.sqlite_analysis_repository import SQLiteAnalysisRepository


def get_analysis_repository() -> AnalysisRepository:
    settings = get_settings()
    if settings.analysis_repository == "sqlite":
        return SQLiteAnalysisRepository(settings.analysis_database_path)
    if settings.analysis_repository == "dynamodb":
        table_name = settings.aws_dynamodb_table.strip()
        if not table_name:
            raise AnalysisPersistenceError(
                "ANALYSIS_REPOSITORY=dynamodb requires AWS_DYNAMODB_TABLE to name "
                "an existing table."
            )
        from app.services.dynamodb_analysis_repository import (
            DynamoDBAnalysisRepository,
        )

        return DynamoDBAnalysisRepository(
            table_name=table_name,
            region=settings.aws_region,
        )
    raise AnalysisPersistenceError("ANALYSIS_REPOSITORY is not supported.")


def check_analysis_store() -> None:
    get_analysis_repository().check_available()


def save_analysis(analysis: AnalysisResponse) -> None:
    get_analysis_repository().save_analysis(analysis)


def get_analysis(analysis_id: UUID) -> AnalysisResponse | None:
    return get_analysis_repository().get_analysis(analysis_id)


def save_failed_analysis(
    analysis_id: UUID,
    *,
    error_code: str,
    error_message: str,
) -> None:
    get_analysis_repository().save_failed_analysis(
        analysis_id,
        error_code=error_code,
        error_message=error_message,
    )


def get_failed_analysis(analysis_id: UUID) -> FailedAnalysis | None:
    return get_analysis_repository().get_failed_analysis(analysis_id)


def list_analysis_history(
    *,
    limit: int,
    cursor: str | None = None,
) -> AnalysisHistoryPage:
    return get_analysis_repository().list_history(limit=limit, cursor=cursor)
