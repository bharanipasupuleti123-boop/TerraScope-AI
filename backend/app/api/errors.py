from __future__ import annotations


class APIError(Exception):
    """An expected API failure with a stable, client-facing error code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        metadata: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.metadata = metadata or {}
