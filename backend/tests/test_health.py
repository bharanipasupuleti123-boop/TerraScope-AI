from fastapi.testclient import TestClient

from app.api.routes import config, health
from app.core.config import Settings
from app.main import _frontend_origins, app
from app.services import analysis_store

client = TestClient(app)


def test_health_endpoint_returns_service_status() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "TerraScope AI API",
        "analysis_store": "available",
    }


def test_health_reports_storage_unavailable_without_exposing_path(
    monkeypatch, tmp_path
) -> None:
    blocked_parent = tmp_path / "file-not-directory"
    blocked_parent.write_text("occupied", encoding="utf-8")
    monkeypatch.setattr(
        analysis_store,
        "get_settings",
        lambda: Settings(analysis_database_path=blocked_parent / "analyses.sqlite3"),
    )

    response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "storage_unavailable"
    assert "file-not-directory" not in response.text


def test_public_config_returns_configured_aoi_limit(monkeypatch) -> None:
    monkeypatch.setattr(
        config,
        "get_settings",
        lambda: Settings(max_aoi_area_square_km=275),
    )

    response = client.get("/api/v1/config")

    assert response.status_code == 200
    assert response.json() == {"max_aoi_area_square_km": 275}


def test_cors_allows_configured_frontend_origin() -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_allows_satellite_post_from_configured_frontend_origin() -> None:
    response = client.options(
        "/api/v1/satellite/sentinel-2/retrieve",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


def test_cors_allows_frontend_loopback_alias_for_analysis_post() -> None:
    response = client.options(
        "/api/v1/analyses",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "POST" in response.headers["access-control-allow-methods"]


def test_non_loopback_frontend_origin_is_not_expanded() -> None:
    assert _frontend_origins("https://dashboard.example") == [
        "https://dashboard.example",
    ]


def test_cors_rejects_other_origins() -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
