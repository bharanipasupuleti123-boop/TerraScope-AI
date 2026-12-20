import logging
import re
from threading import RLock

import ee
from google.api_core.exceptions import DeadlineExceeded
from google.auth.exceptions import GoogleAuthError
from google.auth.exceptions import DefaultCredentialsError
from googleapiclient.errors import HttpError
from requests.exceptions import RequestException, Timeout

from app.core.config import get_settings
from app.schemas.earth_engine import EarthEngineStatusResponse

logger = logging.getLogger(__name__)
_initialization_lock = RLock()
_initialized_project_id: str | None = None
_CONNECTIVITY_TEST = "TerraScope AI connected!"
_SENSITIVE_ERROR_VALUE = re.compile(
    r"(?i)(access[_-]?token|refresh[_-]?token|client[_-]?secret|authorization|password)"
    r"([\"'=: ]+)([^,\s\"']+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+\S+")


class EarthEngineUnavailableError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


def _error_reason(error: Exception) -> str:
    if isinstance(error, (DefaultCredentialsError, GoogleAuthError)):
        return "authentication_required"
    if isinstance(error, (Timeout, TimeoutError, DeadlineExceeded)):
        return "timeout"
    if isinstance(error, (RequestException, OSError)):
        return "service_unavailable"
    if isinstance(error, HttpError):
        status_code = getattr(error.resp, "status", None)
        if status_code == 401:
            return "authentication_required"
        if status_code in (403, 404):
            return "project_or_access_error"
        return "earth_engine_api_error"
    if isinstance(error, ee.EEException):
        detail = str(error).lower()
        if any(
            marker in detail
            for marker in (
                "permission",
                "forbidden",
                "not authorized",
                "not registered",
                "project",
                "access denied",
            )
        ):
            return "project_or_access_error"
        return "earth_engine_api_error"
    if isinstance(error, ValueError):
        return "project_or_access_error"
    return "initialization_failed"


def _error_message(reason: str) -> str:
    return {
        "authentication_required": (
            "Earth Engine credentials are missing or invalid. Authenticate the "
            "Windows account that runs this backend."
        ),
        "project_or_access_error": (
            "Earth Engine could not access the configured project. Check EE_PROJECT_ID "
            "and project permissions."
        ),
        "earth_engine_api_error": (
            "Earth Engine returned an API error while checking connectivity."
        ),
        "timeout": "Earth Engine status check timed out. Try again shortly.",
        "service_unavailable": (
            "Earth Engine could not be reached. Check the network and try again."
        ),
        "initialization_failed": (
            "Earth Engine initialization failed. Check the backend configuration "
            "and server logs."
        ),
    }[reason]


def _safe_error_detail(error: Exception) -> str:
    detail = _BEARER_TOKEN.sub("Bearer [redacted]", str(error))
    detail = _SENSITIVE_ERROR_VALUE.sub(r"\1\2[redacted]", detail)
    return " ".join(detail.split())[:400]


def _log_failure(error: Exception, reason: str) -> None:
    log = logger.error if reason == "initialization_failed" else logger.warning
    log(
        "Earth Engine request failed: reason=%s exception_type=%s detail=%s",
        reason,
        type(error).__name__,
        _safe_error_detail(error),
    )


def _status_for_error(error: Exception) -> EarthEngineStatusResponse:
    reason = _error_reason(error)
    _log_failure(error, reason)
    return EarthEngineStatusResponse(
        available=False,
        project_id_configured=True,
        reason=reason,
        message=_error_message(reason),
    )


def _initialize(project_id: str) -> None:
    global _initialized_project_id
    with _initialization_lock:
        if _initialized_project_id != project_id:
            ee.Initialize(project=project_id)
            _initialized_project_id = project_id


def check_earth_engine_availability() -> EarthEngineStatusResponse:
    project_id = get_settings().ee_project_id
    if not project_id or not project_id.strip():
        return EarthEngineStatusResponse(
            available=False,
            project_id_configured=False,
            reason="not_configured",
            message="Set EE_PROJECT_ID to a Google Cloud project with Earth Engine enabled.",
        )

    try:
        _initialize(project_id.strip())
        response = ee.String(_CONNECTIVITY_TEST).getInfo()
        if response != _CONNECTIVITY_TEST:
            raise ee.EEException(
                "Earth Engine connectivity test returned an unexpected response."
            )
    except Exception as error:
        return _status_for_error(error)

    return EarthEngineStatusResponse(
        available=True,
        project_id_configured=True,
        reason=None,
        message="Earth Engine is authenticated and responding.",
    )


def initialize_earth_engine() -> None:
    project_id = get_settings().ee_project_id
    if not project_id or not project_id.strip():
        raise EarthEngineUnavailableError(
            "not_configured",
            "Set EE_PROJECT_ID to a Google Cloud project with Earth Engine enabled.",
        )
    try:
        _initialize(project_id.strip())
    except Exception as error:
        reason = _error_reason(error)
        _log_failure(error, reason)
        raise EarthEngineUnavailableError(
            reason,
            _error_message(reason),
        ) from error
