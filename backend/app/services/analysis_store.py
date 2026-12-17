import logging
import sqlite3
from contextlib import closing
from uuid import UUID

from app.core.config import get_settings
from app.schemas.analyses import AnalysisResponse

logger = logging.getLogger(__name__)


class AnalysisPersistenceError(Exception):
    """Raised when an analysis cannot be stored or read from SQLite."""


def _connect() -> sqlite3.Connection:
    database_path = get_settings().analysis_database_path
    connection: sqlite3.Connection | None = None
    try:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database_path, timeout=10)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                analysis_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                response_json TEXT NOT NULL
            )
            """
        )
        return connection
    except (OSError, sqlite3.Error) as error:
        if connection is not None:
            connection.close()
        logger.error("Analysis database could not be opened (%s).", type(error).__name__)
        raise AnalysisPersistenceError(
            "The analysis store is unavailable. Check backend storage configuration."
        ) from error


def save_analysis(analysis: AnalysisResponse) -> None:
    try:
        with closing(_connect()) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO analyses (analysis_id, created_at, response_json)
                    VALUES (?, ?, ?)
                    """,
                    (
                        str(analysis.analysis_id),
                        analysis.created_at.isoformat(),
                        analysis.model_dump_json(),
                    ),
                )
    except AnalysisPersistenceError:
        raise
    except sqlite3.Error as error:
        logger.error("Analysis could not be persisted (%s).", type(error).__name__)
        raise AnalysisPersistenceError(
            "The completed analysis could not be saved."
        ) from error


def get_analysis(analysis_id: UUID) -> AnalysisResponse | None:
    try:
        with closing(_connect()) as connection:
            with connection:
                row = connection.execute(
                    "SELECT response_json FROM analyses WHERE analysis_id = ?",
                    (str(analysis_id),),
                ).fetchone()
    except AnalysisPersistenceError:
        raise
    except sqlite3.Error as error:
        logger.error("Analysis could not be loaded (%s).", type(error).__name__)
        raise AnalysisPersistenceError(
            "The analysis store is unavailable. Check backend storage configuration."
        ) from error

    if row is None:
        return None

    try:
        return AnalysisResponse.model_validate_json(row[0])
    except (TypeError, ValueError) as error:
        logger.error("Persisted analysis record is invalid (%s).", type(error).__name__)
        raise AnalysisPersistenceError(
            "A stored analysis record is invalid and cannot be returned."
        ) from error
