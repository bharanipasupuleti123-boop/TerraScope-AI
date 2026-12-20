from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from pydantic import ValidationError

from app.api.routes import satellite
from app.schemas.analysis import ObservationPeriod
from app.schemas.change_detection import AreaMeasurement
from app.schemas.land_cover import (
    DYNAMIC_WORLD_CLASS_NAMES,
    DynamicWorldPeriodSummary,
    LandCoverMapLayer,
)
from app.schemas.land_cover_transitions import (
    DynamicWorldTransitionAreaSummary,
    DynamicWorldTransitionRequest,
    DynamicWorldTransitionResponse,
    transition_map_palette,
)
from app.services import land_cover_service, land_cover_transition_service
from app.core.config import get_settings
from app.services.earth_engine_service import EarthEngineUnavailableError
from app.services.land_cover_service import DynamicWorldAnalysisResult
from app.services.land_cover_transition_service import (
    LandCoverTransitionAnalysisError,
    encode_transition_grid,
    retrieve_dynamic_world_transition_analysis,
    summarize_transition_grid,
)
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def mock_earth_engine_reducer(monkeypatch) -> None:
    monkeypatch.setattr(
        land_cover_transition_service.ee.Reducer,
        "sum",
        Mock(return_value=MagicMock()),
    )


def _period_summary(period: str) -> DynamicWorldPeriodSummary:
    layer = LandCoverMapLayer(
        tile_url_template="https://earthengine.example/{z}/{x}/{y}",
        visualization_min=0,
        visualization_max=8,
        palette=land_cover_service.CLASS_PALETTE,
        attribution=land_cover_service.MAP_ATTRIBUTION,
    )
    probability_layer = LandCoverMapLayer(
        tile_url_template="https://earthengine.example/probability/{z}/{x}/{y}",
        visualization_min=0,
        visualization_max=1,
        palette=land_cover_service.TOP_CLASS_PROBABILITY_PALETTE,
        attribution=land_cover_service.MAP_ATTRIBUTION,
    )
    return DynamicWorldPeriodSummary(
        period=period,
        start_date=date(2024 if period == "baseline" else 2025, 11, 1),
        end_date=date(2024 if period == "baseline" else 2025, 12, 1),
        candidate_observation_count=4,
        first_observation_date=date(2024 if period == "baseline" else 2025, 11, 2),
        last_observation_date=date(2024 if period == "baseline" else 2025, 11, 28),
        mean_source_cloud_cover_percent=12,
        valid_coverage_percent=90,
        mean_contributing_observations_per_valid_pixel=2.5,
        mean_top_class_probability=0.7,
        valid_area_hectares=0.08,
        classes=land_cover_service._build_class_summaries(
            {band: 1 / 9 for band in land_cover_service.PROBABILITY_BANDS},
            0.08,
            period,
        ),
        label_map_layer=layer,
        probability_map_layer=probability_layer,
        warnings=[],
    )


def _period_products(period: str):
    return SimpleNamespace(
        summary=_period_summary(period),
        mean_probability_image=MagicMock(name=f"{period}_mean_probabilities"),
        modal_label=MagicMock(name=f"{period}_modal_label"),
        quality_filtered_collection=MagicMock(name=f"{period}_collection"),
    )


def _transition_statistics(
    *,
    study_area_m2: float = 1_000,
    baseline_area_m2: float = 800,
    comparison_area_m2: float = 900,
    common_area_m2: float = 700,
    populated: dict[int, float] | None = None,
) -> dict[str, float]:
    statistics = {
        "study_region_m2": study_area_m2,
        "baseline_valid_area_m2": baseline_area_m2,
        "comparison_valid_area_m2": comparison_area_m2,
        "common_valid_area_m2": common_area_m2,
    }
    statistics.update({f"transition_{code}_m2": 0.0 for code in range(81)})
    for code, area in (populated or {}).items():
        statistics[f"transition_{code}_m2"] = area
    return statistics


def _request() -> DynamicWorldTransitionRequest:
    return DynamicWorldTransitionRequest()


def _unavailable_response() -> DynamicWorldTransitionResponse:
    request = _request()
    empty_area = AreaMeasurement(hectares=0, square_kilometres=0)
    return DynamicWorldTransitionResponse(
        dataset="GOOGLE/DYNAMICWORLD/V1",
        output_crs="SR-ORG:6974",
        output_resolution_m=10,
        class_order=list(DYNAMIC_WORLD_CLASS_NAMES),
        probability_bands=land_cover_service.PROBABILITY_BANDS,
        study_region=request.study_region(),
        available=False,
        baseline=None,
        comparison=None,
        areas=DynamicWorldTransitionAreaSummary(
            study_region_area=AreaMeasurement(
                hectares=10,
                square_kilometres=0.1,
            ),
            baseline_valid_area=None,
            comparison_valid_area=None,
            common_valid_area=empty_area,
            transition_matrix_area=None,
            common_valid_coverage_percent=0,
        ),
        baseline_classification_map_layer=None,
        comparison_classification_map_layer=None,
        transition_map_layer=None,
        interpretation_note="No transitions available.",
        warnings=["Missing observations."],
    )


def test_transition_request_uses_configured_hyderabad_demonstration_defaults() -> None:
    request = _request()

    assert request.center == (78.4867, 17.385)
    assert request.buffer_radius_m == 5_000
    assert request.baseline_period == ObservationPeriod(
        start_date=date(2024, 11, 1),
        end_date=date(2024, 12, 1),
    )
    assert request.comparison_period == ObservationPeriod(
        start_date=date(2025, 11, 1),
        end_date=date(2025, 12, 1),
    )
    assert len(request.resolved_area_of_interest().coordinates[0]) == 129


def test_transition_request_accepts_custom_point_buffer_and_periods() -> None:
    request = DynamicWorldTransitionRequest.model_validate(
        {
            "center": [-122.42, 37.77],
            "buffer_radius_m": 2_000,
            "baseline_period": {
                "start_date": "2022-01-01",
                "end_date": "2022-01-31",
            },
            "comparison_period": {
                "start_date": "2023-01-01",
                "end_date": "2023-01-31",
            },
        }
    )

    assert request.center == (-122.42, 37.77)
    assert request.buffer_radius_m == 2_000
    assert request.study_region().center == (-122.42, 37.77)


def test_transition_request_defaults_follow_environment_configuration(monkeypatch) -> None:
    monkeypatch.setenv("DYNAMIC_WORLD_STUDY_LONGITUDE", "12.5")
    monkeypatch.setenv("DYNAMIC_WORLD_STUDY_LATITUDE", "-4.25")
    monkeypatch.setenv("DYNAMIC_WORLD_BUFFER_RADIUS_M", "1500")
    monkeypatch.setenv("DYNAMIC_WORLD_BASELINE_START_DATE", "2020-06-01")
    monkeypatch.setenv("DYNAMIC_WORLD_BASELINE_END_DATE", "2020-06-30")
    monkeypatch.setenv("DYNAMIC_WORLD_COMPARISON_START_DATE", "2021-06-01")
    monkeypatch.setenv("DYNAMIC_WORLD_COMPARISON_END_DATE", "2021-06-30")
    get_settings.cache_clear()
    try:
        request = DynamicWorldTransitionRequest()
    finally:
        get_settings.cache_clear()

    assert request.center == (12.5, -4.25)
    assert request.buffer_radius_m == 1_500
    assert request.baseline_period.start_date == date(2020, 6, 1)
    assert request.comparison_period.end_date == date(2021, 6, 30)


def test_transition_request_rejects_bad_coordinates_dates_and_ambiguous_region() -> None:
    with pytest.raises(ValidationError):
        DynamicWorldTransitionRequest.model_validate(
            {"center": [181, 17.3]}
        )
    with pytest.raises(ValidationError, match="baseline_period must end before"):
        DynamicWorldTransitionRequest.model_validate(
            {
                "baseline_period": {
                    "start_date": "2024-11-01",
                    "end_date": "2025-11-01",
                },
                "comparison_period": {
                    "start_date": "2025-11-01",
                    "end_date": "2025-12-01",
                },
            }
        )
    polygon = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [0.01, 0], [0.01, 0.01], [0, 0]]],
    }
    with pytest.raises(ValidationError, match="either area_of_interest or center"):
        DynamicWorldTransitionRequest.model_validate(
            {"area_of_interest": polygon, "center": [0.005, 0.005]}
        )
    with pytest.raises(ValidationError, match="exceeds the"):
        DynamicWorldTransitionRequest.model_validate(
            {"buffer_radius_m": 100_000}
        )


def test_transition_code_encoding_preserves_common_valid_mask() -> None:
    encoded = encode_transition_grid(
        [[1, 2, 7], [6, 1, 0]],
        [[6, 7, 1], [1, 6, 8]],
        baseline_valid=[[True, True, True], [True, False, True]],
        comparison_valid=[[True, True, False], [True, True, True]],
    )

    assert encoded == [[15, 25, None], [55, None, 8]]


def test_transition_code_encoding_rejects_invalid_class_and_grid_shapes() -> None:
    with pytest.raises(ValueError, match="integers from 0 to 8"):
        encode_transition_grid([[9]], [[0]])
    with pytest.raises(ValueError, match="matching dimensions"):
        encode_transition_grid([[1]], [[1, 2]])


def test_synthetic_pixel_areas_are_conserved_and_missing_pixels_are_excluded() -> None:
    summary = summarize_transition_grid(
        baseline_classes=[[1, 2], [7, 6]],
        comparison_classes=[[6, 7], [1, 2]],
        pixel_areas_m2=[[100.0, 200.0], [300.0, 400.0]],
        baseline_valid=[[True, True], [True, False]],
        comparison_valid=[[True, False], [True, True]],
    )

    assert summary["baseline_valid_area_m2"] == pytest.approx(600)
    assert summary["comparison_valid_area_m2"] == pytest.approx(800)
    assert summary["common_valid_area_m2"] == pytest.approx(400)
    assert summary["transition_areas_m2"][15] == pytest.approx(100)
    assert summary["transition_areas_m2"][64] == pytest.approx(300)
    assert sum(summary["transition_areas_m2"].values()) == pytest.approx(
        summary["common_valid_area_m2"]
    )


def test_synthetic_pixel_area_rejects_zero_and_non_finite_measurements() -> None:
    with pytest.raises(ValueError, match="finite and greater than zero"):
        summarize_transition_grid([[1]], [[2]], [[0.0]])
    with pytest.raises(ValueError, match="finite and greater than zero"):
        summarize_transition_grid([[1]], [[2]], [[float("nan")]])


def test_dominant_class_uses_first_maximum_probability_band() -> None:
    image = MagicMock()
    probability_bands = image.select.return_value
    array_image = probability_bands.toArray.return_value
    argmax_image = array_image.arrayArgmax.return_value
    dominant_image = argmax_image.arrayGet.return_value
    class_image = MagicMock()
    dominant_image.toInt16.return_value = class_image
    common_mask = MagicMock()

    result = land_cover_transition_service._dominant_probability_class(
        image,
        common_mask,
    )

    image.select.assert_called_once_with(land_cover_service.PROBABILITY_BANDS)
    probability_bands.toArray.assert_called_once_with()
    array_image.arrayArgmax.assert_called_once_with()
    argmax_image.arrayGet.assert_called_once_with([0])
    dominant_image.toInt16.assert_called_once_with()
    class_image.updateMask.assert_called_once_with(common_mask)
    class_image.updateMask.return_value.rename.assert_called_once_with(
        "dominant_class"
    )
    assert result is class_image.updateMask.return_value.rename.return_value


def test_transition_service_encodes_image_and_returns_all_81_cells(monkeypatch) -> None:
    request = _request()
    baseline = _period_products("baseline")
    comparison = _period_products("comparison")
    analysis = DynamicWorldAnalysisResult(
        response=SimpleNamespace(
            available=True,
            baseline=baseline.summary,
            comparison=comparison.summary,
            warnings=[],
        ),
        baseline=baseline,
        comparison=comparison,
    )
    baseline_mask = MagicMock(name="baseline_valid_mask")
    comparison_mask = MagicMock(name="comparison_valid_mask")
    common_mask = MagicMock(name="common_valid_mask")
    baseline_class = MagicMock(name="baseline_dominant_class")
    comparison_class = MagicMock(name="comparison_dominant_class")
    transition_image = MagicMock(name="transition_code_image")
    baseline_mask.And.return_value = common_mask
    transition_code = baseline_class.multiply.return_value
    transition_code.add.return_value = transition_image
    transition_image.toInt16.return_value = transition_image
    transition_image.updateMask.return_value = transition_image
    transition_image.rename.return_value = transition_image
    monkeypatch.setattr(
        land_cover_transition_service,
        "_valid_probability_mask",
        Mock(side_effect=[baseline_mask, comparison_mask]),
    )
    monkeypatch.setattr(
        land_cover_transition_service,
        "_dominant_probability_class",
        Mock(side_effect=[baseline_class, comparison_class]),
    )
    area_image = MagicMock(name="area_statistics_image")
    make_area_image = Mock(return_value=area_image)
    monkeypatch.setattr(
        land_cover_transition_service,
        "_area_statistics_image",
        make_area_image,
    )
    monkeypatch.setattr(
        land_cover_service,
        "_reduce_region",
        Mock(
            return_value=SimpleNamespace(
                getInfo=Mock(
                    return_value=_transition_statistics(
                        populated={15: 300, 25: 400},
                    )
                )
            )
        ),
    )
    map_layer = LandCoverMapLayer(
        tile_url_template="https://earthengine.example/{z}/{x}/{y}",
        visualization_min=0,
        visualization_max=80,
        palette=["#000000"] * 81,
        attribution=land_cover_service.MAP_ATTRIBUTION,
    )
    create_map_layer = Mock(return_value=map_layer)
    monkeypatch.setattr(
        land_cover_service,
        "_create_map_layer",
        create_map_layer,
    )
    polygon = MagicMock()
    monkeypatch.setattr(
        land_cover_transition_service.ee.Geometry,
        "Polygon",
        Mock(return_value=polygon),
    )
    monkeypatch.setattr(
        land_cover_transition_service,
        "initialize_earth_engine",
        Mock(),
    )
    monkeypatch.setattr(
        land_cover_service,
        "retrieve_dynamic_world_analysis",
        Mock(return_value=analysis),
    )

    response = retrieve_dynamic_world_transition_analysis(request)

    assert response.available is True
    assert len(response.transition_matrix) == 9
    assert all(len(row.cells) == 9 for row in response.transition_matrix)
    assert len(response.ranked_transitions) == 2
    assert response.ranked_transitions[0].transition_code == 25
    assert response.areas.study_region_area.square_kilometres == pytest.approx(0.001)
    assert response.areas.common_valid_area.hectares == pytest.approx(0.07)
    assert response.areas.transition_matrix_area.hectares == pytest.approx(0.07)
    assert response.areas.common_valid_coverage_percent == pytest.approx(70)
    assert baseline_class.multiply.assert_called_once_with(9) is None
    transition_code.add.assert_called_once_with(comparison_class)
    assert response.priority_transitions[0].transition_code == 15
    assert response.priority_transitions[0].priority_categories == ["trees_to_built"]
    make_area_image.assert_called_once_with(
        baseline,
        comparison,
        common_mask,
        transition_image,
    )
    assert create_map_layer.call_count == 3
    assert len(transition_map_palette()) == 81
    assert len(set(transition_map_palette())) == 81


def test_transition_service_rejects_non_conserving_earth_engine_areas(monkeypatch) -> None:
    request = _request()
    baseline = _period_products("baseline")
    comparison = _period_products("comparison")
    analysis = DynamicWorldAnalysisResult(
        response=SimpleNamespace(
            available=True,
            baseline=baseline.summary,
            comparison=comparison.summary,
            warnings=[],
        ),
        baseline=baseline,
        comparison=comparison,
    )
    baseline_mask = MagicMock()
    comparison_mask = MagicMock()
    baseline_mask.And.return_value = MagicMock()
    monkeypatch.setattr(
        land_cover_transition_service,
        "_valid_probability_mask",
        Mock(side_effect=[baseline_mask, comparison_mask]),
    )
    baseline_class = MagicMock()
    comparison_class = MagicMock()
    transition_image = MagicMock()
    baseline_class.multiply.return_value.add.return_value = transition_image
    monkeypatch.setattr(
        land_cover_transition_service,
        "_dominant_probability_class",
        Mock(side_effect=[baseline_class, comparison_class]),
    )
    transition_image.toInt16.return_value = transition_image
    transition_image.updateMask.return_value = transition_image
    transition_image.rename.return_value = transition_image
    monkeypatch.setattr(
        land_cover_transition_service,
        "_area_statistics_image",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        land_cover_service,
        "_reduce_region",
        Mock(
            return_value=SimpleNamespace(
                getInfo=Mock(
                    return_value=_transition_statistics(
                        populated={15: 500},
                    )
                )
            )
        ),
    )
    monkeypatch.setattr(
        land_cover_transition_service.ee.Geometry,
        "Polygon",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        land_cover_transition_service,
        "initialize_earth_engine",
        Mock(),
    )
    monkeypatch.setattr(
        land_cover_service,
        "retrieve_dynamic_world_analysis",
        Mock(return_value=analysis),
    )

    with pytest.raises(
        LandCoverTransitionAnalysisError,
        match="do not conserve",
    ):
        retrieve_dynamic_world_transition_analysis(request)


def test_transition_service_reports_missing_period_without_making_transitions(
    monkeypatch,
) -> None:
    request = _request()
    analysis = DynamicWorldAnalysisResult(
        response=SimpleNamespace(
            available=False,
            baseline=None,
            comparison=None,
            warnings=["No baseline observations."],
        ),
        baseline=None,
        comparison=None,
    )
    monkeypatch.setattr(
        land_cover_transition_service,
        "_area_only_statistics",
        Mock(return_value={"study_region_m2": 1_000_000}),
    )
    monkeypatch.setattr(
        land_cover_transition_service.ee.Geometry,
        "Polygon",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        land_cover_transition_service,
        "initialize_earth_engine",
        Mock(),
    )
    monkeypatch.setattr(
        land_cover_service,
        "retrieve_dynamic_world_analysis",
        Mock(return_value=analysis),
    )

    response = retrieve_dynamic_world_transition_analysis(request)

    assert response.available is False
    assert response.transition_matrix == []
    assert response.ranked_transitions == []
    assert response.baseline is None
    assert response.areas.transition_matrix_area is None
    assert any("unavailable" in warning for warning in response.warnings)


def test_transition_route_uses_configured_defaults_and_handles_earth_engine_errors(
    monkeypatch,
) -> None:
    result = _unavailable_response()
    retrieve = Mock(return_value=result)
    monkeypatch.setattr(
        satellite,
        "retrieve_dynamic_world_transition_analysis",
        retrieve,
    )

    response = client.post(
        "/api/v1/satellite/dynamic-world/transitions",
        json={},
    )

    assert response.status_code == 200
    retrieve.assert_called_once()
    request = retrieve.call_args.args[0]
    assert request.center == (78.4867, 17.385)
    assert request.buffer_radius_m == 5_000

    retrieve.side_effect = EarthEngineUnavailableError(
        "authentication_required",
        "Earth Engine authentication is required.",
    )
    unavailable = client.post(
        "/api/v1/satellite/dynamic-world/transitions",
        json={},
    )
    assert unavailable.status_code == 503


def test_transition_route_maps_earth_engine_computation_failures_to_502(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        satellite,
        "retrieve_dynamic_world_transition_analysis",
        Mock(
            side_effect=LandCoverTransitionAnalysisError(
                "Dynamic World transition analysis failed."
            )
        ),
    )

    response = client.post(
        "/api/v1/satellite/dynamic-world/transitions",
        json={},
    )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "transition_analysis_failed"
    assert response.json()["error"]["message"] == "Dynamic World transition analysis failed."
