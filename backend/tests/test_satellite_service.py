from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import ee
import pytest

from app.schemas.analysis import SatelliteRetrievalRequest
from app.schemas.land_cover import DynamicWorldComparisonResponse
from app.services import satellite_service
from app.services.land_cover_service import (
    DynamicWorldAnalysisResult,
    PROBABILITY_BANDS,
)

VALID_REQUEST = {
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
    "baseline_period": {
        "start_date": "2022-01-01",
        "end_date": "2022-03-31",
    },
    "comparison_period": {
        "start_date": "2023-01-01",
        "end_date": "2023-03-31",
    },
}


def make_period_mocks(
    *,
    image_count: int = 4,
    coverage_fraction: float = 0.9,
    mean_observations: float = 2.5,
    first_timestamp: int = 1640995200000,
    last_timestamp: int = 1648771200000,
    cloud_cover: float = 18.0,
    map_url: str = "https://earthengine.example/maps/test/tiles/{z}/{x}/{y}",
) -> dict[str, MagicMock]:
    collection = MagicMock()
    collection.filterBounds.return_value = collection
    collection.filterDate.return_value = collection
    masked_collection = MagicMock()
    collection.map.return_value = masked_collection

    count_image = MagicMock()
    count_projected = MagicMock()
    count_unmasked = MagicMock()
    coverage_mask = MagicMock()
    coverage_band = MagicMock()
    observations_band = MagicMock()
    statistics_image = MagicMock()

    selected_image = MagicMock()
    selected_image.count.return_value = count_image
    masked_collection.select.return_value = selected_image
    count_image.setDefaultProjection.return_value = count_projected
    count_projected.unmask.return_value = count_unmasked
    count_unmasked.gt.return_value = coverage_mask
    coverage_mask.rename.return_value = coverage_band
    count_unmasked.rename.return_value = observations_band
    coverage_band.addBands.return_value = statistics_image
    statistics_image.reduceRegion.return_value.getInfo.return_value = {
        "valid_coverage": coverage_fraction,
        "valid_observations": mean_observations,
    }

    composite = MagicMock()
    projected_composite = MagicMock()
    clipped_composite = MagicMock()
    visualized_composite = MagicMock()
    selected_image.median.return_value = composite
    composite.setDefaultProjection.return_value = projected_composite
    projected_composite.clip.return_value = clipped_composite
    clipped_composite.visualize.return_value = visualized_composite
    visualized_composite.getMapId.return_value = {
        "tile_fetcher": SimpleNamespace(url_format=map_url)
    }

    return {
        "collection": collection,
        "masked_collection": masked_collection,
        "composite": composite,
        "map_image": visualized_composite,
        "image_count": image_count,
        "coverage_fraction": coverage_fraction,
        "mean_observations": mean_observations,
        "first_timestamp": first_timestamp,
        "last_timestamp": last_timestamp,
        "cloud_cover": cloud_cover,
        "map_url": map_url,
    }


def configure_earth_engine_mocks(monkeypatch, periods: list[dict]) -> MagicMock:
    geometry = MagicMock()
    monkeypatch.setattr(satellite_service, "initialize_earth_engine", Mock())
    monkeypatch.setattr(
        satellite_service,
        "calculate_index_comparisons",
        Mock(return_value=[]),
    )
    dynamic_world_response = DynamicWorldComparisonResponse(
        dataset="GOOGLE/DYNAMICWORLD/V1",
        output_crs="SR-ORG:6974",
        output_resolution_m=10,
        available=False,
        probability_bands=PROBABILITY_BANDS,
        max_scene_cloud_cover_percent=35,
        minimum_top1_probability=0.5,
        minimum_image_count_warning_threshold=3,
        low_coverage_warning_threshold_percent=80,
        probability_interpretation_note="Mock Dynamic World results.",
        transition_interpretation_note="Mock transition interpretation.",
        baseline=None,
        comparison=None,
        possible_vegetation_to_built_transitions=[],
        warnings=["Mock period data unavailable."],
    )
    monkeypatch.setattr(
        satellite_service,
        "retrieve_dynamic_world_analysis",
        Mock(
            return_value=DynamicWorldAnalysisResult(
                response=dynamic_world_response,
                baseline=None,
                comparison=None,
            )
        ),
    )
    monkeypatch.setattr(satellite_service.ee.Geometry, "Polygon", Mock(return_value=geometry))
    collections = [period["collection"] for period in periods]
    monkeypatch.setattr(
        satellite_service.ee,
        "ImageCollection",
        Mock(side_effect=collections),
    )
    dictionaries = []
    for period in periods:
        dictionary = MagicMock()
        dictionary.getInfo.return_value = {
            "image_count": period["image_count"],
            "first_timestamp": period["first_timestamp"],
            "last_timestamp": period["last_timestamp"],
            "mean_scene_cloud_cover": period["cloud_cover"],
        }
        dictionaries.append(dictionary)
    monkeypatch.setattr(
        satellite_service.ee,
        "Dictionary",
        Mock(side_effect=dictionaries),
    )
    monkeypatch.setattr(
        satellite_service.ee.Reducer,
        "mean",
        Mock(return_value=MagicMock()),
    )
    return geometry


def test_scl_mask_retains_only_clear_land_and_water_classes() -> None:
    image = MagicMock()
    scl = image.select.return_value
    mask = scl.remap.return_value.eq.return_value

    result = satellite_service._mask_sentinel2_clouds(image)

    image.select.assert_called_once_with("SCL")
    scl.remap.assert_called_once_with([4, 5, 6], [1, 1, 1], defaultValue=0)
    scl.remap.return_value.eq.assert_called_once_with(1)
    image.updateMask.assert_called_once_with(mask)
    assert result is image.updateMask.return_value
    assert satellite_service.MASKED_SCL_CLASSES == [0, 1, 2, 3, 7, 8, 9, 10, 11]


def test_retrieval_filters_both_periods_and_returns_metadata_and_leaflet_tiles(
    monkeypatch,
) -> None:
    baseline = make_period_mocks(first_timestamp=1640995200000)
    comparison = make_period_mocks(
        first_timestamp=1672531200000,
        last_timestamp=1679961600000,
        map_url="https://earthengine.example/maps/comparison/tiles/{z}/{x}/{y}",
    )
    geometry = configure_earth_engine_mocks(monkeypatch, [baseline, comparison])
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    response = satellite_service.retrieve_sentinel2_comparison(request)

    assert response.dataset == "COPERNICUS/S2_SR_HARMONIZED"
    assert response.composite_method == "median"
    assert response.composite_bands == satellite_service.COMPOSITE_BANDS
    assert response.native_band_resolutions_m["B2"] == 10
    assert response.native_band_resolutions_m["B11"] == 20
    assert response.output_crs == "SR-ORG:6974"
    assert response.output_resolution_m == 20
    assert response.seasonal_windows_match is True
    assert response.baseline.available_image_count == 4
    assert response.baseline.valid_coverage_percent == pytest.approx(90)
    assert response.baseline.mean_valid_observations_per_pixel == pytest.approx(2.5)
    assert response.baseline.first_observation_date == date(2022, 1, 1)
    assert response.baseline.mean_scene_cloud_cover_percent == pytest.approx(18)
    assert response.baseline.map_layer.tile_url_template == baseline["map_url"]
    assert response.comparison.map_layer.tile_url_template == comparison["map_url"]
    assert response.indexes == []
    assert response.dynamic_world.available is False
    assert response.change_detection.status == "insufficient evidence"
    assert "Sentinel-2" in response.baseline.map_layer.attribution

    baseline["collection"].filterBounds.assert_called_once_with(geometry)
    baseline["collection"].filterDate.assert_called_once_with(
        "2022-01-01",
        "2022-04-01",
    )
    comparison["collection"].filterDate.assert_called_once_with(
        "2023-01-01",
        "2023-04-01",
    )
    baseline["collection"].map.assert_called_once_with(
        satellite_service._mask_sentinel2_clouds
    )
    baseline["masked_collection"].select.assert_any_call(
        satellite_service.COMPOSITE_BANDS
    )
    baseline["composite"].setDefaultProjection.assert_called_once_with(
        crs="SR-ORG:6974",
        scale=20,
    )
    baseline["map_image"].getMapId.assert_called_once_with()
    satellite_service.calculate_index_comparisons.assert_called_once()
    satellite_service.retrieve_dynamic_world_analysis.assert_called_once_with(
        SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    )


def test_retrieval_runs_only_requested_analysis_modules(monkeypatch) -> None:
    baseline = make_period_mocks(first_timestamp=1640995200000)
    comparison = make_period_mocks(
        first_timestamp=1672531200000,
        last_timestamp=1679961600000,
    )
    configure_earth_engine_mocks(monkeypatch, [baseline, comparison])
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    response = satellite_service.retrieve_sentinel2_comparison(
        request,
        requested_modules={"indices"},
    )

    assert response.indexes == []
    assert response.dynamic_world is None
    assert response.change_detection is None
    satellite_service.calculate_index_comparisons.assert_called_once()
    satellite_service.retrieve_dynamic_world_analysis.assert_not_called()


def test_retrieval_warns_for_few_images_and_low_valid_coverage(monkeypatch) -> None:
    baseline = make_period_mocks(image_count=2, coverage_fraction=0.65)
    comparison = make_period_mocks(
        first_timestamp=1672531200000,
        last_timestamp=1679961600000,
    )
    configure_earth_engine_mocks(monkeypatch, [baseline, comparison])
    request_data = {
        **VALID_REQUEST,
        "comparison_period": {
            "start_date": "2023-02-01",
            "end_date": "2023-04-30",
        },
    }
    request = SatelliteRetrievalRequest.model_validate(request_data)

    response = satellite_service.retrieve_sentinel2_comparison(request)

    assert response.seasonal_windows_match is False
    assert response.warnings
    assert len(response.baseline.warnings) == 2
    assert "Only 2 candidate image(s)" in response.baseline.warnings[0]
    assert "cover 65.0% of the AOI" in response.baseline.warnings[1]


def test_retrieval_rejects_period_without_images(monkeypatch) -> None:
    baseline = make_period_mocks(image_count=0)
    comparison = make_period_mocks(first_timestamp=1672531200000)
    configure_earth_engine_mocks(monkeypatch, [baseline, comparison])
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    with pytest.raises(
        satellite_service.InsufficientSatelliteObservationsError,
        match="No Sentinel-2 observations intersect the AOI during the baseline period",
    ):
        satellite_service.retrieve_sentinel2_comparison(request)


def test_retrieval_rejects_period_with_no_valid_pixels_after_masking(monkeypatch) -> None:
    baseline = make_period_mocks(coverage_fraction=0)
    comparison = make_period_mocks(first_timestamp=1672531200000)
    configure_earth_engine_mocks(monkeypatch, [baseline, comparison])
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    with pytest.raises(
        satellite_service.InsufficientSatelliteObservationsError,
        match="No valid Sentinel-2 pixels remain after SCL masking",
    ):
        satellite_service.retrieve_sentinel2_comparison(request)


def test_retrieval_logs_earth_engine_traceback_without_exposing_sdk_details(
    monkeypatch, caplog
) -> None:
    monkeypatch.setattr(
        satellite_service,
        "initialize_earth_engine",
        Mock(),
    )
    monkeypatch.setattr(
        satellite_service.ee.Geometry,
        "Polygon",
        Mock(side_effect=ee.EEException("private API detail")),
    )
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    with pytest.raises(
        satellite_service.SatelliteRetrievalError,
        match="EEException.*full diagnostic",
    ):
        satellite_service.retrieve_sentinel2_comparison(request)

    assert "private API detail" in caplog.text
    assert any(record.exc_info for record in caplog.records)
