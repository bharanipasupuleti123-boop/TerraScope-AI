from typing import Literal

from pydantic import BaseModel


class EarthEngineStatusResponse(BaseModel):
    available: bool
    project_id_configured: bool
    reason: Literal[
        "authentication_required",
        "project_or_access_error",
        "earth_engine_api_error",
        "service_unavailable",
        "timeout",
        "initialization_failed",
        "not_configured",
    ] | None
    message: str
