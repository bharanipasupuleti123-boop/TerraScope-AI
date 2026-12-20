from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient

from app.api.routes import analyses
from app.core.config import Settings
from app.main import app
from app.schemas.satellite import (
    ObservationMetadata,
    SatelliteComparisonResponse,
    SatelliteMapLayer,
)
from app.services import analysis_orchestration_service, analysis_store, object_storage
from app.services.earth_engine_service import EarthEngineUnavailableError
from app.services.satellite_service import (
    InsufficientSatelliteObservationsError,
    SatelliteRetrievalError,
    SatelliteRetrievalTimeoutError,
)

client = TestClient(app)
VALID_ANALYSIS_REQUEST = {
    "area_of_interest": {
        "type": "Polygon",
        "coordinates": [
            [
                [-122.5, 37.7],
                [-122.4, 37.7],
                [-122.4, 37.8],
                [-122.5, 37.7],
            ]
        ],
    },
    "baseline_start_date": "2022-01-01",
    "baseline_end_date": "2022-03-31",
    "comparison_start_date": "2023-01-01",
    "comparison_end_date": "2023-03-31",
    "requested_analysis_modules": ["indices"],
}


def _satellite_metadata(year: int) -> ObservationMetadata:
    return ObservationMetadata(
        start_date=date(year, 1, 1),
        end_date=date(year, 3, 31),
        available_image_count=3,
        first_observation_date=date(year, 1, 10),
        last_observation_date=date(year, 3, 20),
        mean_scene_cloud_cover_percent=15,
        valid_coverage_percent=90,
        mean_valid_observations_per_pixel=2,
        map_layer=SatelliteMapLayer(
            tile_url_template=f"https://example.test/{year}/{{z}}/{{x}}/{{y}}",
            attribution="Test satellite imagery",
        ),
        warnings=[],
    )


def _satellite_response() -> SatelliteComparisonResponse:
    return SatelliteComparisonResponse(
        dataset="COPERNICUS/S2_SR_HARMONIZED",
        composite_method="median",
        composite_bands=["B2", "B3", "B4"],
        native_band_resolutions_m={"B2": 10, "B3": 10, "B4": 10},
        cloud_mask_method="SCL",
        masked_scl_classes=[0, 1, 2, 3, 7, 8, 9, 10, 11],
        output_crs="SR-ORG:6974",
        output_resolution_m=20,
        seasonal_windows_match=True,
        minimum_image_count_warning_threshold=3,
        low_coverage_warning_threshold_percent=80,
        warnings=[],
        baseline=_satellite_metadata(2022),
        comparison=_satellite_metadata(2023),
        indexes=[],
        dynamic_world=None,
        change_detection=None,
    )


def _install_temporary_analysis_database(monkeypatch, path) -> None:
    settings = Settings(
        analysis_database_path=path,
        object_storage_path=path.parent / "artifacts",
    )
    monkeypatch.setattr(
        analysis_store,
        "get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        object_storage,
        "get_settings",
        lambda: settings,
    )


def test_post_analysis_persists_result_and_get_returns_it(
    monkeypatch,
    tmp_path,
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    module_calls: list[set[str]] = []

    def retrieve(_, *, requested_modules: set[str]):
        module_calls.append(requested_modules)
        return _satellite_response()

    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        retrieve,
    )

    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)

    assert created.status_code == 201
    result = created.json()
    analysis_id = UUID(result["analysis_id"])
    assert result["satellite_sources"] == ["COPERNICUS/S2_SR_HARMONIZED"]
    assert result["requested_analysis_modules"] == ["indices"]
    assert result["ndvi_results"] is None
    assert result["selected_region_area_square_kilometres"] > 0
    assert result["spatial_resolution"]["sentinel2_composite_m"] == 20
    assert result["data_quality"]["sentinel2_baseline"]["available_image_count"] == 3
    assert module_calls == [{"indices"}]

    loaded = client.get(f"/api/v1/analyses/{analysis_id}")

    assert loaded.status_code == 200
    assert loaded.json() == result

    restarted_backend = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from uuid import UUID; "
                "from app.services.analysis_store import get_analysis; "
                f"print(get_analysis(UUID('{analysis_id}')).analysis_id)"
            ),
        ],
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "ANALYSIS_DATABASE_PATH": str(tmp_path / "analyses.sqlite3"),
        },
        capture_output=True,
        check=True,
        text=True,
    )
    assert restarted_backend.stdout.strip() == str(analysis_id)


def test_schema_initialization_migrates_legacy_database_without_losing_records(
    monkeypatch, tmp_path
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "source.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    saved_result = created.json()
    analysis_id = saved_result["analysis_id"]

    legacy_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(legacy_path) as connection:
        connection.execute(
            """
            CREATE TABLE analyses (
                analysis_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                response_json TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO analyses (analysis_id, created_at, response_json) VALUES (?, ?, ?)",
            (
                analysis_id,
                saved_result["created_at"],
                json.dumps(saved_result),
            ),
        )
    _install_temporary_analysis_database(monkeypatch, legacy_path)

    loaded = client.get(f"/api/v1/analyses/{analysis_id}")

    assert loaded.status_code == 200
    assert loaded.json() == saved_result
    with sqlite3.connect(legacy_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 1
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='failed_analyses'"
        ).fetchone() is not None


def test_get_analysis_returns_not_found_for_unknown_id(monkeypatch, tmp_path) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")

    response = client.get(
        "/api/v1/analyses/00000000-0000-0000-0000-000000000001"
    )

    assert response.status_code == 404
    assert response.json()["error"] == {
        "code": "analysis_not_found",
        "message": "Analysis was not found.",
        "analysis_id": "00000000-0000-0000-0000-000000000001",
    }


def test_openapi_documents_analysis_endpoints() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/earth-engine/status" in paths
    assert "post" in paths["/api/v1/analyses"]
    assert "get" in paths["/api/v1/analyses/{analysis_id}"]
    assert "get" in paths["/api/v1/analyses/{analysis_id}/report.pdf"]
    assert "get" in paths["/api/v1/analyses/history"]
    assert "get" in paths["/api/v1/analyses/{analysis_id}/export.json"]


def test_get_analysis_report_returns_downloadable_pdf(monkeypatch, tmp_path) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    analysis_id = created.json()["analysis_id"]

    response = client.get(
        f"/api/v1/analyses/{analysis_id}/report.pdf",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert analysis_id in response.headers["content-disposition"]
    assert response.headers["x-storage-backend"] == "local"
    assert response.headers["x-object-key"] == f"analyses/{analysis_id}/report.pdf"
    assert response.headers["x-download-reference"].endswith(
        f"/api/v1/analyses/{analysis_id}/report.pdf"
    )
    assert response.headers["etag"]
    assert "X-Download-Reference" in response.headers["access-control-expose-headers"]
    assert response.content.startswith(b"%PDF-")
    assert len(response.content) > 1_000
    assert b"TerraScope AI" in response.content
    assert b"Analysis summary" in response.content
    assert b"Analysis completed" in response.content
    assert b"Satellite data sources" in response.content
    assert b"Data availability" in response.content
    assert b"Observation sources and quality" in response.content
    assert b"Environmental indices" in response.content
    assert b"Land-cover model outputs" in response.content
    assert b"Probability-weighted" in response.content
    assert b"Evidence strength and interpretation" in response.content
    assert b"Uncertainties and limitations" in response.content
    assert b"masking" in response.content


def test_analysis_export_is_saved_and_returns_object_metadata(
    monkeypatch, tmp_path
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    analysis_id = created.json()["analysis_id"]

    exported = client.get(f"/api/v1/analyses/{analysis_id}/export.json")

    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/json"
    assert exported.json() == created.json()
    assert exported.headers["x-storage-backend"] == "local"
    assert exported.headers["x-object-key"] == f"analyses/{analysis_id}/export.json"
    assert exported.headers["x-download-reference"].endswith(
        f"/api/v1/analyses/{analysis_id}/export.json"
    )

    metadata = client.get(
        f"/api/v1/analyses/{analysis_id}/artifacts/export/metadata"
    )
    assert metadata.status_code == 200
    assert metadata.json()["content_length"] == len(exported.content)
    assert metadata.json()["download_reference"] == exported.headers["x-download-reference"]


def test_s3_report_configuration_errors_are_explicit_and_do_not_succeed(
    monkeypatch, tmp_path
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    analysis_id = created.json()["analysis_id"]
    monkeypatch.setattr(
        object_storage,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            storage_backend="s3",
            aws_s3_bucket="",
        ),
    )

    response = client.get(f"/api/v1/analyses/{analysis_id}/report.pdf")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "artifact_storage_unavailable"
    assert "AWS_S3_BUCKET" in response.json()["error"]["message"]
    assert response.headers["content-type"] == "application/json"


def test_get_analysis_report_returns_not_found_for_unknown_id() -> None:
    response = client.get(
        "/api/v1/analyses/00000000-0000-0000-0000-000000000001/report.pdf"
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "analysis_not_found"
    assert response.json()["error"]["message"] == "Analysis was not found."


def test_post_analysis_rejects_invalid_request_without_running_analysis(
    monkeypatch,
) -> None:
    create = Mock()
    monkeypatch.setattr(analyses, "create_analysis", create)
    invalid_request = {
        **VALID_ANALYSIS_REQUEST,
        "baseline_end_date": "2023-01-01",
    }

    response = client.post("/api/v1/analyses", json=invalid_request)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert response.json()["error"]["message"] == "Request validation failed."
    assert response.json()["error"]["details"]
    create.assert_not_called()


def test_post_analysis_maps_earth_engine_and_timeout_failures(
    monkeypatch, tmp_path,
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(
            side_effect=EarthEngineUnavailableError(
                "authentication_required",
                "Authenticate Earth Engine.",
            )
        ),
    )
    unavailable = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    assert unavailable.status_code == 503

    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(
            side_effect=SatelliteRetrievalTimeoutError(
                "Satellite analysis timed out."
            )
        ),
    )
    timed_out = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    assert timed_out.status_code == 504

    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(
            side_effect=EarthEngineUnavailableError(
                "timeout",
                "Earth Engine initialization timed out.",
            )
        ),
    )
    earth_engine_timeout = client.post(
        "/api/v1/analyses",
        json=VALID_ANALYSIS_REQUEST,
    )
    assert earth_engine_timeout.status_code == 504

    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(side_effect=SatelliteRetrievalError("Earth Engine retrieval failed.")),
    )
    retrieval_failure = client.post(
        "/api/v1/analyses",
        json=VALID_ANALYSIS_REQUEST,
    )
    assert retrieval_failure.status_code == 502


def test_post_analysis_maps_missing_observations_to_unprocessable(
    monkeypatch, tmp_path,
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(
            side_effect=InsufficientSatelliteObservationsError(
                "No valid imagery."
            )
        ),
    )

    response = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "insufficient_observations"
    assert response.json()["error"]["message"] == "No valid imagery."


def test_failed_analysis_is_saved_and_report_is_unavailable(
    monkeypatch, tmp_path
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(side_effect=SatelliteRetrievalError("Satellite retrieval failed.")),
    )

    submitted = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)

    assert submitted.status_code == 502
    error = submitted.json()["error"]
    assert error["code"] == "analysis_failed"
    analysis_id = error["analysis_id"]

    retrieved = client.get(f"/api/v1/analyses/{analysis_id}")
    assert retrieved.status_code == 409
    assert retrieved.json()["error"]["code"] == "analysis_failed"
    assert retrieved.json()["error"]["failure_code"] == "analysis_failed"
    assert retrieved.json()["error"]["message"] == "Satellite retrieval failed."

    report = client.get(f"/api/v1/analyses/{analysis_id}/report.pdf")
    assert report.status_code == 409
    assert report.json()["error"]["code"] == "report_unavailable"


def test_unexpected_analysis_failure_is_logged_and_sanitized(
    monkeypatch, tmp_path, caplog
) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(side_effect=RuntimeError("private SQL connection detail")),
    )

    response = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "analysis_internal_error"
    assert "private SQL connection detail" not in response.text
    assert "private SQL connection detail" in caplog.text
    failed = client.get(f"/api/v1/analyses/{error['analysis_id']}")
    assert failed.status_code == 409
    assert failed.json()["error"]["failure_code"] == "internal_error"


def test_analysis_history_pages_completed_and_failed_records(monkeypatch, tmp_path) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    completed = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    monkeypatch.setattr(
        analyses,
        "create_analysis",
        Mock(side_effect=SatelliteRetrievalError("Satellite retrieval failed.")),
    )
    failed = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)

    first_page = client.get("/api/v1/analyses/history?limit=1")

    assert first_page.status_code == 200
    assert len(first_page.json()["analyses"]) == 1
    assert first_page.json()["analyses"][0]["status"] == "failed"
    assert first_page.json()["analyses"][0]["analysis_id"] == failed.json()["error"]["analysis_id"]
    cursor = first_page.json()["next_cursor"]
    assert cursor

    second_page = client.get(
        "/api/v1/analyses/history",
        params={"limit": 1, "cursor": cursor},
    )
    assert second_page.status_code == 200
    assert second_page.json()["analyses"][0]["status"] == "completed"
    assert second_page.json()["analyses"][0]["analysis_id"] == completed.json()["analysis_id"]
