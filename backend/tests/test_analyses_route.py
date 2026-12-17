from datetime import date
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
from app.services import analysis_orchestration_service, analysis_store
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
    monkeypatch.setattr(
        analysis_store,
        "get_settings",
        lambda: Settings(analysis_database_path=path),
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


def test_get_analysis_returns_not_found_for_unknown_id(monkeypatch, tmp_path) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")

    response = client.get(
        "/api/v1/analyses/00000000-0000-0000-0000-000000000001"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Analysis was not found."


def test_openapi_documents_analysis_endpoints() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/earth-engine/status" in paths
    assert "post" in paths["/api/v1/analyses"]
    assert "get" in paths["/api/v1/analyses/{analysis_id}"]
    assert "get" in paths["/api/v1/analyses/{analysis_id}/report.pdf"]


def test_get_analysis_report_returns_downloadable_pdf(monkeypatch, tmp_path) -> None:
    _install_temporary_analysis_database(monkeypatch, tmp_path / "analyses.sqlite3")
    monkeypatch.setattr(
        analysis_orchestration_service,
        "retrieve_sentinel2_comparison",
        Mock(return_value=_satellite_response()),
    )
    created = client.post("/api/v1/analyses", json=VALID_ANALYSIS_REQUEST)
    analysis_id = created.json()["analysis_id"]

    response = client.get(f"/api/v1/analyses/{analysis_id}/report.pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert analysis_id in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF-")
    assert len(response.content) > 1_000
    assert b"Environmental monitoring report" in response.content
    assert b"Satellite data sources" in response.content
    assert b"Observation sources and quality" in response.content
    assert b"Environmental indices" in response.content
    assert b"Land-cover model outputs" in response.content
    assert b"Evidence strength and interpretation" in response.content
    assert b"Uncertainties and limitations" in response.content


def test_get_analysis_report_returns_not_found_for_unknown_id() -> None:
    response = client.get(
        "/api/v1/analyses/00000000-0000-0000-0000-000000000001/report.pdf"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Analysis was not found."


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
    create.assert_not_called()


def test_post_analysis_maps_earth_engine_and_timeout_failures(
    monkeypatch,
) -> None:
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
    monkeypatch,
) -> None:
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
    assert response.json()["detail"] == "No valid imagery."
