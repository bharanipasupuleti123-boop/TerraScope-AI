import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from app.schemas.analyses import AnalysisResponse
from app.services.analysis_repository import (
    AnalysisHistoryCursorError,
    AnalysisHistoryEntry,
    AnalysisHistoryPage,
    AnalysisPersistenceError,
    FailedAnalysis,
    encode_cursor,
)

logger = logging.getLogger(__name__)
_SCHEMA_VERSION = 1


class SQLiteAnalysisRepository:
    """SQLite-backed analysis repository with additive schema initialization."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    @staticmethod
    def _validate_schema(connection: sqlite3.Connection) -> None:
        analysis_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(analyses)")
        }
        if not {"analysis_id", "created_at", "response_json"}.issubset(
            analysis_columns
        ):
            raise sqlite3.DatabaseError(
                "The existing analyses table does not match the supported schema."
            )
        failed_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(failed_analyses)")
        }
        if not {
            "analysis_id",
            "failed_at",
            "error_code",
            "error_message",
        }.issubset(failed_columns):
            raise sqlite3.DatabaseError(
                "The failed_analyses table does not match the supported schema."
            )

    @classmethod
    def _validate_legacy_analysis_table(cls, connection: sqlite3.Connection) -> None:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(analyses)")
        }
        if not {"analysis_id", "created_at", "response_json"}.issubset(columns):
            raise sqlite3.DatabaseError(
                "The existing analyses table does not match the supported schema."
            )

    @classmethod
    def _initialize_schema(cls, connection: sqlite3.Connection) -> None:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version > _SCHEMA_VERSION:
            raise sqlite3.DatabaseError(
                "The analysis database was created by a newer backend version."
            )
        if version == _SCHEMA_VERSION:
            cls._validate_schema(connection)
            return

        connection.execute("BEGIN IMMEDIATE")
        try:
            # Recheck after acquiring the write lock in case another worker
            # completed the migration while this connection was waiting.
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version > _SCHEMA_VERSION:
                raise sqlite3.DatabaseError(
                    "The analysis database was created by a newer backend version."
                )
            if version == 0:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analyses (
                        analysis_id TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        response_json TEXT NOT NULL
                    )
                    """
                )
                cls._validate_legacy_analysis_table(connection)
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS failed_analyses (
                        analysis_id TEXT PRIMARY KEY,
                        failed_at TEXT NOT NULL,
                        error_code TEXT NOT NULL,
                        error_message TEXT NOT NULL
                    )
                    """
                )
                connection.execute("PRAGMA user_version = 1")
            cls._validate_schema(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def _connect(self) -> sqlite3.Connection:
        connection: sqlite3.Connection | None = None
        try:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.database_path, timeout=10)
            connection.execute("PRAGMA foreign_keys = ON")
            self._initialize_schema(connection)
            return connection
        except (OSError, sqlite3.Error) as error:
            if connection is not None:
                if connection.in_transaction:
                    connection.rollback()
                connection.close()
            logger.exception("Analysis SQLite database could not be initialized.")
            raise AnalysisPersistenceError(
                "The SQLite analysis repository is unavailable. Check its configured path."
            ) from error

    def check_available(self) -> None:
        try:
            with closing(self._connect()) as connection:
                connection.execute("SELECT 1").fetchone()
        except AnalysisPersistenceError:
            raise
        except sqlite3.Error as error:
            logger.exception("Analysis SQLite health check failed.")
            raise AnalysisPersistenceError(
                "The SQLite analysis repository is unavailable."
            ) from error

    def save_analysis(self, analysis: AnalysisResponse) -> None:
        try:
            with closing(self._connect()) as connection:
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
            logger.exception("Analysis could not be persisted to SQLite.")
            raise AnalysisPersistenceError(
                "The completed analysis could not be saved to SQLite."
            ) from error

    def get_analysis(self, analysis_id: UUID) -> AnalysisResponse | None:
        try:
            with closing(self._connect()) as connection:
                with connection:
                    row = connection.execute(
                        "SELECT response_json FROM analyses WHERE analysis_id = ?",
                        (str(analysis_id),),
                    ).fetchone()
        except AnalysisPersistenceError:
            raise
        except sqlite3.Error as error:
            logger.exception("Analysis could not be loaded from SQLite.")
            raise AnalysisPersistenceError(
                "The SQLite analysis repository is unavailable."
            ) from error

        if row is None:
            return None
        try:
            return AnalysisResponse.model_validate_json(row[0])
        except (TypeError, ValueError) as error:
            logger.exception("Persisted SQLite analysis record is invalid.")
            raise AnalysisPersistenceError(
                "A stored analysis record is invalid and cannot be returned."
            ) from error

    def save_failed_analysis(
        self,
        analysis_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        failed_at = datetime.now(timezone.utc)
        try:
            with closing(self._connect()) as connection:
                with connection:
                    connection.execute(
                        """
                        INSERT INTO failed_analyses
                            (analysis_id, failed_at, error_code, error_message)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            str(analysis_id),
                            failed_at.isoformat(),
                            error_code,
                            error_message,
                        ),
                    )
        except AnalysisPersistenceError:
            raise
        except sqlite3.Error as error:
            logger.exception("Failed analysis could not be persisted to SQLite.")
            raise AnalysisPersistenceError(
                "The failed analysis could not be recorded in SQLite."
            ) from error

    def get_failed_analysis(self, analysis_id: UUID) -> FailedAnalysis | None:
        try:
            with closing(self._connect()) as connection:
                with connection:
                    row = connection.execute(
                        """
                        SELECT failed_at, error_code, error_message
                        FROM failed_analyses WHERE analysis_id = ?
                        """,
                        (str(analysis_id),),
                    ).fetchone()
        except AnalysisPersistenceError:
            raise
        except sqlite3.Error as error:
            logger.exception("Failed analysis could not be loaded from SQLite.")
            raise AnalysisPersistenceError(
                "The SQLite analysis repository is unavailable."
            ) from error

        if row is None:
            return None
        try:
            return FailedAnalysis(
                analysis_id=analysis_id,
                failed_at=datetime.fromisoformat(row[0]),
                error_code=row[1],
                error_message=row[2],
            )
        except (TypeError, ValueError) as error:
            logger.exception("Persisted SQLite failure record is invalid.")
            raise AnalysisPersistenceError(
                "A stored analysis failure record is invalid."
            ) from error

    def list_history(
        self,
        *,
        limit: int,
        cursor: str | None = None,
    ) -> AnalysisHistoryPage:
        cursor_values: tuple[str, str] | None = None
        if cursor:
            from app.services.analysis_repository import decode_cursor

            decoded = decode_cursor(cursor)
            created_at = decoded.get("created_at")
            analysis_id = decoded.get("analysis_id")
            if not isinstance(created_at, str) or not isinstance(analysis_id, str):
                raise AnalysisHistoryCursorError(
                    "The analysis history cursor is invalid."
                )
            try:
                UUID(analysis_id)
                datetime.fromisoformat(created_at)
            except ValueError as error:
                raise AnalysisHistoryCursorError(
                    "The analysis history cursor is invalid."
                ) from error
            cursor_values = (created_at, analysis_id)

        query = """
            WITH history AS (
                SELECT analysis_id, created_at, 'completed' AS status,
                       NULL AS failure_code
                FROM analyses
                UNION ALL
                SELECT analysis_id, failed_at AS created_at, 'failed' AS status,
                       error_code AS failure_code
                FROM failed_analyses
            )
            SELECT analysis_id, created_at, status, failure_code
            FROM history
        """
        parameters: list[object] = []
        if cursor_values is not None:
            query += " WHERE created_at < ? OR (created_at = ? AND analysis_id < ?)"
            parameters.extend((cursor_values[0], cursor_values[0], cursor_values[1]))
        query += " ORDER BY created_at DESC, analysis_id DESC LIMIT ?"
        parameters.append(limit + 1)

        try:
            with closing(self._connect()) as connection:
                with connection:
                    rows = connection.execute(query, parameters).fetchall()
        except AnalysisPersistenceError:
            raise
        except sqlite3.Error as error:
            logger.exception("Analysis history could not be loaded from SQLite.")
            raise AnalysisPersistenceError(
                "The SQLite analysis repository is unavailable."
            ) from error

        has_more = len(rows) > limit
        selected_rows = rows[:limit]
        entries = [
            AnalysisHistoryEntry(
                analysis_id=UUID(row[0]),
                created_at=datetime.fromisoformat(row[1]),
                status=row[2],
                failure_code=row[3],
            )
            for row in selected_rows
        ]
        next_cursor = None
        if has_more and selected_rows:
            last = selected_rows[-1]
            next_cursor = encode_cursor(
                {"created_at": last[1], "analysis_id": last[0]}
            )
        return AnalysisHistoryPage(entries=entries, next_cursor=next_cursor)
