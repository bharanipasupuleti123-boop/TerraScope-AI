from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app.schemas.analysis import (
    DynamicWorldQualityOptions,
    ObservationPeriod,
    SatelliteRetrievalRequest,
)
from app.schemas.land_cover import (
    DynamicWorldPeriodSummary,
    LandCoverMapLayer,
)
from app.services import land_cover_service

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


def _probabilities() -> dict[str, float]:
    values = {band: 0.05 for band in land_cover_service.PROBABILITY_BANDS}
    values["trees"] = 0.6
    values["water"] = 0.1
    values["built"] = 0.0
    return values


def _make_period_summary(
    period_name: str,
    start_date: date,
    end_date: date,
) -> DynamicWorldPeriodSummary:
    layer = LandCoverMapLayer(
        tile_url_template="https://earthengine.example/tiles/{z}/{x}/{y}",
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
        period=period_name,
        start_date=start_date,
        end_date=end_date,
        candidate_observation_count=4,
        first_observation_date=start_date,
        last_observation_date=end_date,
        mean_source_cloud_cover_percent=12,
        valid_coverage_percent=90,
        mean_contributing_observations_per_valid_pixel=2.5,
        mean_top_class_probability=0.7,
        valid_area_hectares=90,
        classes=land_cover_service._build_class_summaries(
            _probabilities(),
            90,
            period_name,
        ),
        label_map_layer=layer,
        probability_map_layer=probability_layer,
        warnings=[],
    )


def test_masks_each_observation_below_configured_top1_probability(
    monkeypatch,
) -> None:
    reducer = MagicMock()
    monkeypatch.setattr(
        land_cover_service.ee.Reducer,
        "max",
        Mock(return_value=reducer),
    )
    image = MagicMock()
    probability_bands = image.select.return_value
    top1_probability = probability_bands.reduce.return_value
    confidence_mask = top1_probability.gte.return_value

    result = land_cover_service._mask_low_top1_probability(image, 0.72)

    image.select.assert_called_once_with(land_cover_service.PROBABILITY_BANDS)
    probability_bands.reduce.assert_called_once_with(reducer)
    top1_probability.gte.assert_called_once_with(0.72)
    image.updateMask.assert_called_once_with(confidence_mask)
    assert result is image.updateMask.return_value


def test_class_summaries_keep_probabilities_and_probability_weighted_area() -> None:
    summaries = land_cover_service._build_class_summaries(
        _probabilities(),
        valid_area_hectares=120,
        period_name="baseline",
    )

    assert len(summaries) == 9
    assert summaries[1].class_name == "Trees"
    assert summaries[1].mean_probability == pytest.approx(0.6)
    assert summaries[1].probability_weighted_area_hectares == pytest.approx(72)
    assert summaries[1].probability_weighted_area_percent == pytest.approx(60)
    assert summaries[6].class_name == "Built area"
    assert summaries[6].probability_weighted_area_hectares == 0


def test_transition_summary_omits_zero_areas_and_converts_square_metres() -> None:
    statistics = {
        f"vegetation_{class_id}_to_built_m2": (
            25_000 if class_id == 1 else 0
        )
        for class_id in land_cover_service.VEGETATION_CLASS_IDS
    }

    transitions = land_cover_service._parse_vegetation_to_built_transitions(
        statistics
    )

    assert len(transitions) == 1
    assert transitions[0].source_class_id == 1
    assert transitions[0].source_class_name == "Trees"
    assert transitions[0].target_class_name == "Built area"
    assert transitions[0].modal_label_area_hectares == pytest.approx(2.5)


def test_period_without_matching_scenes_returns_explicit_missing_data_warning(
    monkeypatch,
) -> None:
    geometry = MagicMock()
    dynamic_world = MagicMock()
    dynamic_world.filterBounds.return_value = dynamic_world
    dynamic_world.filterDate.return_value = dynamic_world
    source_sentinel_2 = MagicMock()
    source_sentinel_2.filterBounds.return_value = source_sentinel_2
    source_sentinel_2.filterDate.return_value = source_sentinel_2
    source_sentinel_2.filter.return_value = source_sentinel_2
    linked_collection = MagicMock()
    dynamic_world.linkCollection.return_value = linked_collection
    linked_collection.filter.return_value = linked_collection
    metadata = MagicMock()
    metadata.getInfo.return_value = {"image_count": 0}
    monkeypatch.setattr(
        land_cover_service.ee,
        "ImageCollection",
        Mock(side_effect=[dynamic_world, source_sentinel_2]),
    )
    monkeypatch.setattr(land_cover_service.ee, "Dictionary", Mock(return_value=metadata))
    monkeypatch.setattr(
        land_cover_service.ee.Filter,
        "lte",
        Mock(return_value=MagicMock()),
    )
    period = ObservationPeriod(start_date=date(2022, 1, 1), end_date=date(2022, 3, 31))
    quality = DynamicWorldQualityOptions(
        max_scene_cloud_cover_percent=20,
        minimum_top1_probability=0.7,
    )

    result = land_cover_service._get_period(
        geometry,
        period,
        "baseline",
        quality,
    )

    assert result.summary is None
    assert result.modal_label is None
    assert "No Dynamic World observations" in result.warnings[0]
    dynamic_world.filterBounds.assert_called_once_with(geometry)
    dynamic_world.filterDate.assert_called_once_with("2022-01-01", "2022-04-01")
    source_sentinel_2.filter.assert_called_once()
    dynamic_world.linkCollection.assert_called_once_with(
        source_sentinel_2,
        linkedProperties=["CLOUDY_PIXEL_PERCENTAGE"],
    )
    linked_collection.filter.assert_called_once()


def test_period_summarizes_class_probability_area_and_map_layers(monkeypatch) -> None:
    dynamic_world = MagicMock()
    dynamic_world.filterBounds.return_value = dynamic_world
    dynamic_world.filterDate.return_value = dynamic_world
    source_sentinel_2 = MagicMock()
    source_sentinel_2.filterBounds.return_value = source_sentinel_2
    source_sentinel_2.filterDate.return_value = source_sentinel_2
    source_sentinel_2.filter.return_value = source_sentinel_2
    linked_collection = MagicMock()
    dynamic_world.linkCollection.return_value = linked_collection
    linked_collection.filter.return_value = linked_collection
    quality_collection = MagicMock()
    linked_collection.map.return_value = quality_collection

    selected_labels = MagicMock()
    count_image = MagicMock()
    selected_labels.count.return_value = count_image
    modal_label = MagicMock()
    selected_labels.mode.return_value = modal_label
    selected_probabilities = MagicMock()
    probability_composite = MagicMock()
    projected_probabilities = MagicMock()
    clipped_probabilities = MagicMock()
    selected_probabilities.mean.return_value = probability_composite
    probability_composite.setDefaultProjection.return_value = projected_probabilities
    projected_probabilities.clip.return_value = clipped_probabilities
    quality_collection.select.side_effect = lambda bands: (
        selected_labels if bands == "label" else selected_probabilities
    )

    projected_count = MagicMock()
    count_image.setDefaultProjection.return_value = projected_count
    projected_label = MagicMock()
    clipped_label = MagicMock()
    modal_label.setDefaultProjection.return_value = projected_label
    projected_label.clip.return_value = clipped_label
    map_images = []
    for tile_path in ("label", "probability"):
        visualized = MagicMock()
        visualized.getMapId.return_value = {
            "tile_fetcher": SimpleNamespace(
                url_format=f"https://earthengine.example/{tile_path}/{{z}}/{{x}}/{{y}}"
            )
        }
        map_images.append(visualized)
    clipped_label.visualize.return_value = map_images[0]
    top_class_probability = MagicMock()
    clipped_probabilities.reduce.return_value = top_class_probability
    top_class_probability.rename.return_value = top_class_probability
    top_class_probability.visualize.return_value = map_images[1]

    metadata = MagicMock()
    metadata.getInfo.return_value = {
        "image_count": 4,
        "first_timestamp": 1640995200000,
        "last_timestamp": 1648771200000,
        "mean_source_cloud_cover": 16,
    }
    summary = MagicMock()
    summary.getInfo.return_value = {
        "probability_means": _probabilities(),
        "valid_area_m2": 900_000,
        "total_area_m2": 1_000_000,
        "coverage_fraction": 0.9,
        "mean_observation_count": 2.5,
        "mean_top_class_probability": 0.7,
    }
    monkeypatch.setattr(
        land_cover_service.ee,
        "ImageCollection",
        Mock(side_effect=[dynamic_world, source_sentinel_2]),
    )
    monkeypatch.setattr(
        land_cover_service.ee,
        "Dictionary",
        Mock(side_effect=[metadata, summary]),
    )
    monkeypatch.setattr(
        land_cover_service,
        "_reduce_region",
        Mock(
            side_effect=[
                {"water": 0.05},
                SimpleNamespace(get=Mock(return_value=900_000)),
                SimpleNamespace(get=Mock(return_value=1_000_000)),
                SimpleNamespace(get=Mock(return_value=0.9)),
                SimpleNamespace(get=Mock(return_value=2.5)),
                SimpleNamespace(get=Mock(return_value=0.7)),
            ]
        ),
    )
    monkeypatch.setattr(land_cover_service.ee, "Image", MagicMock())
    monkeypatch.setattr(land_cover_service.ee.Reducer, "max", Mock(return_value=Mock()))
    monkeypatch.setattr(land_cover_service.ee.Reducer, "mean", Mock(return_value=Mock()))
    monkeypatch.setattr(land_cover_service.ee.Reducer, "sum", Mock(return_value=Mock()))
    monkeypatch.setattr(
        land_cover_service.ee.Filter,
        "lte",
        Mock(return_value=MagicMock()),
    )

    result = land_cover_service._get_period(
        MagicMock(),
        ObservationPeriod(
            start_date=date(2022, 1, 1),
            end_date=date(2022, 3, 31),
        ),
        "baseline",
        DynamicWorldQualityOptions(),
    )

    assert result.summary is not None
    assert result.summary.valid_coverage_percent == pytest.approx(90)
    assert result.summary.valid_area_hectares == pytest.approx(90)
    assert result.summary.mean_contributing_observations_per_valid_pixel == pytest.approx(
        2.5
    )
    assert result.summary.classes[1].probability_weighted_area_hectares == pytest.approx(
        54
    )
    assert result.summary.classes[1].probability_weighted_area_percent == pytest.approx(
        60
    )
    assert result.summary.label_map_layer.tile_url_template.endswith(
        "/label/{z}/{x}/{y}"
    )
    assert result.summary.probability_map_layer.tile_url_template.endswith(
        "/probability/{z}/{x}/{y}"
    )
    assert result.summary.candidate_observation_count == 4
    assert result.summary.mean_source_cloud_cover_percent == pytest.approx(16)
    assert result.modal_label is clipped_label
    linked_collection.map.assert_called_once()
    assert count_image.setDefaultProjection.call_args.kwargs == {
        "crs": "SR-ORG:6974",
        "scale": 10,
    }


def test_comparison_response_includes_transitions_only_when_both_periods_exist(
    monkeypatch,
) -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    baseline_summary = _make_period_summary(
        "baseline",
        request.baseline_period.start_date,
        request.baseline_period.end_date,
    )
    comparison_summary = _make_period_summary(
        "comparison",
        request.comparison_period.start_date,
        request.comparison_period.end_date,
    )
    baseline_label = MagicMock()
    comparison_label = MagicMock()
    monkeypatch.setattr(
        land_cover_service,
        "initialize_earth_engine",
        Mock(),
    )
    monkeypatch.setattr(
        land_cover_service.ee.Geometry,
        "Polygon",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        land_cover_service,
        "_get_period",
        Mock(
            side_effect=[
                land_cover_service._PeriodResult(
                    baseline_summary,
                    baseline_label,
                    [],
                    mean_probability_image=MagicMock(),
                    quality_filtered_collection=MagicMock(),
                ),
                land_cover_service._PeriodResult(
                    comparison_summary,
                    comparison_label,
                    [],
                    mean_probability_image=MagicMock(),
                    quality_filtered_collection=MagicMock(),
                ),
            ]
        ),
    )
    transitions = [
        land_cover_service._parse_vegetation_to_built_transitions(
            {
                f"vegetation_{class_id}_to_built_m2": (
                    10_000 if class_id == 1 else 0
                )
                for class_id in land_cover_service.VEGETATION_CLASS_IDS
            }
        )[0]
    ]
    transition_analysis = Mock(return_value=transitions)
    monkeypatch.setattr(
        land_cover_service,
        "_vegetation_to_built_transitions",
        transition_analysis,
    )

    response = land_cover_service.retrieve_dynamic_world_comparison(request)

    assert response.available is True
    assert response.dataset == "GOOGLE/DYNAMICWORLD/V1"
    assert response.baseline is baseline_summary
    assert response.comparison is comparison_summary
    assert response.probability_bands == land_cover_service.PROBABILITY_BANDS
    assert response.minimum_top1_probability == 0.5
    assert response.possible_vegetation_to_built_transitions == transitions
    assert "not proof of deforestation" in response.transition_interpretation_note
    transition_analysis.assert_called_once_with(
        baseline_label,
        comparison_label,
        land_cover_service.ee.Geometry.Polygon.return_value,
    )


def test_comparison_reports_partial_missing_period_without_transitions(
    monkeypatch,
) -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    comparison_summary = _make_period_summary(
        "comparison",
        request.comparison_period.start_date,
        request.comparison_period.end_date,
    )
    monkeypatch.setattr(land_cover_service, "initialize_earth_engine", Mock())
    monkeypatch.setattr(
        land_cover_service.ee.Geometry,
        "Polygon",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        land_cover_service,
        "_get_period",
        Mock(
            side_effect=[
                land_cover_service._PeriodResult(
                    None,
                    None,
                    ["No baseline observations passed quality filters."],
                ),
                land_cover_service._PeriodResult(
                    comparison_summary,
                    MagicMock(),
                    [],
                    mean_probability_image=MagicMock(),
                    quality_filtered_collection=MagicMock(),
                ),
            ]
        ),
    )
    transition_analysis = Mock()
    monkeypatch.setattr(
        land_cover_service,
        "_vegetation_to_built_transitions",
        transition_analysis,
    )

    response = land_cover_service.retrieve_dynamic_world_comparison(request)

    assert response.available is False
    assert response.baseline is None
    assert response.comparison is comparison_summary
    assert response.possible_vegetation_to_built_transitions == []
    assert any("unavailable" in warning for warning in response.warnings)
    transition_analysis.assert_not_called()

