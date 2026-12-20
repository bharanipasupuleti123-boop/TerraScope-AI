import logging
from urllib.parse import urlsplit, urlunsplit

from fastapi.exceptions import RequestValidationError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.errors import APIError
from app.api.router import api_router
from app.core.config import get_settings
from app.middleware import RequestSizeLimitMiddleware

settings = get_settings()
logger = logging.getLogger(__name__)


def _frontend_origins(frontend_origin: str) -> list[str]:
    parsed = urlsplit(frontend_origin)
    loopback_hosts = {"localhost", "127.0.0.1"}
    if parsed.hostname not in loopback_hosts:
        return [frontend_origin]

    alias_host = "127.0.0.1" if parsed.hostname == "localhost" else "localhost"
    alias_netloc = alias_host
    if parsed.port is not None:
        alias_netloc = f"{alias_netloc}:{parsed.port}"
    alias = urlunsplit((parsed.scheme, alias_netloc, "", "", ""))
    return list(dict.fromkeys((frontend_origin, alias)))


app = FastAPI(title=settings.app_name)
# Keep CORS outside the size limiter so clients can read structured 413 errors.
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins(settings.frontend_origin),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
    expose_headers=[
        "ETag",
        "X-Storage-Backend",
        "X-Object-Key",
        "X-Download-Reference",
    ],
)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    metadata: dict[str, object] | None = None,
) -> JSONResponse:
    error: dict[str, object] = {"code": code, "message": message}
    if metadata:
        error.update(metadata)
    return JSONResponse(status_code=status_code, content={"error": error})


@app.exception_handler(APIError)
async def handle_api_error(_: Request, error: APIError) -> JSONResponse:
    return _error_response(
        error.status_code,
        error.code,
        error.message,
        metadata=error.metadata,
    )


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(
    _: Request,
    error: RequestValidationError,
) -> JSONResponse:
    details = []
    for item in error.errors():
        location = item.get("loc", ())
        field = ".".join(str(part) for part in location if part != "body")
        details.append(
            {
                "field": field or "request",
                "message": item.get("msg", "Invalid value."),
            }
        )
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "invalid_request",
                "message": "Request validation failed.",
                "details": details,
            }
        },
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(
    _: Request,
    error: StarletteHTTPException,
) -> JSONResponse:
    code_by_status = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        422: "invalid_request",
        502: "upstream_error",
        503: "service_unavailable",
        504: "upstream_timeout",
    }
    if error.status_code >= 500:
        message = "The request could not be completed. Check backend logs for details."
    elif isinstance(error.detail, str):
        message = error.detail
    else:
        message = "The request could not be completed."
    return _error_response(
        error.status_code,
        code_by_status.get(error.status_code, "http_error"),
        message,
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    logger.error(
        "Unhandled API error for %s %s (%s).",
        request.method,
        request.url.path,
        type(error).__name__,
        exc_info=(type(error), error, error.__traceback__),
    )
    return _error_response(
        500,
        "internal_error",
        "The request could not be completed. Check backend logs for details.",
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)
