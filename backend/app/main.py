from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings

settings = get_settings()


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
app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins(settings.frontend_origin),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix=settings.api_v1_prefix)
