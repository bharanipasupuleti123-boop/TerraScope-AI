from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from app.schemas.analyses import AnalysisResponse


class AnalysisPersistenceError(Exception):
    """Raised when an analysis repository cannot be reached or used."""


class AnalysisHistoryCursorError(ValueError):
    """Raised when a history cursor is malformed or incompatible."""


@dataclass(frozen=True)
class FailedAnalysis:
    analysis_id: UUID
    failed_at: datetime
    error_code: str
    error_message: str


@dataclass(frozen=True)
class AnalysisHistoryEntry:
    analysis_id: UUID
    created_at: datetime
    status: Literal["completed", "failed"]
    failure_code: str | None = None


@dataclass(frozen=True)
class AnalysisHistoryPage:
    entries: list[AnalysisHistoryEntry]
    next_cursor: str | None


class AnalysisRepository(Protocol):
    def check_available(self) -> None: ...

    def save_analysis(self, analysis: AnalysisResponse) -> None: ...

    def get_analysis(self, analysis_id: UUID) -> AnalysisResponse | None: ...

    def save_failed_analysis(
        self,
        analysis_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> None: ...

    def get_failed_analysis(self, analysis_id: UUID) -> FailedAnalysis | None: ...

    def list_history(self, *, limit: int, cursor: str | None) -> AnalysisHistoryPage: ...


def encode_cursor(value: dict[str, object]) -> str:
    payload = json.dumps(value, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> dict[str, object]:
    try:
        padding = "=" * (-len(cursor) % 4)
        value = json.loads(base64.urlsafe_b64decode(cursor + padding))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AnalysisHistoryCursorError("The analysis history cursor is invalid.") from error
    if not isinstance(value, dict):
        raise AnalysisHistoryCursorError("The analysis history cursor is invalid.")
    return value
