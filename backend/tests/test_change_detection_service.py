from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app.schemas.analysis import SatelliteRetrievalRequest
from app.schemas.change_detection import ChangeMapLayer
from app.services import change_detection_service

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


def test_area_measurements_use_square_metres_not_degrees() -> None:
    result = change_detection_service._area_measurement(1_250_000)

    assert result.hectares == pytest.approx(125)
    assert result.square_kilometres == pytest.approx(1.25)


def test_transition_matrix_converts_pixel_areas_and_ranks_changes(
    monkeypatch,
) -> None:
    statistics = {
        f"transition_{source}_{target}_m2": 0
        for source in range(9)
        for target in range(9)
    }
    statistics.update(
        {
            "transition_1_6_m2": 25_000,
            "transition_2_4_m2": 12_000,
            "transition_7_6_m2": 30_000,
            "paired_valid_area_m2": 900_000,
        }
    )
    pixel_area = MagicMock()
    monkeypatch.setattr(change_detection_service.ee.Image, "pixelArea", Mock(return_value=pixel_area))
    monkeypatch.setattr(
        change_detection_service,
        "_on_change_grid_with_reducer",
        Mock(side_effect=[MagicMock(), MagicMock()]),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_add_masked_area_band",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_reduce_region",
        Mock(return_value=statistics),
    )
    monkeypatch.setattr(
        change_detection_service.ee.Reducer,
        "sum",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        change_detection_service.ee.Reducer,
        "mode",
        Mock(return_value=MagicMock()),
    )

    matrix, important, conversion_area_m2 = (
        change_detection_service._transition_matrix(
            MagicMock(),
            MagicMock(),
            MagicMock(),
        )
    )

    assert matrix is not None
    assert len(matrix.rows) == 9
    assert matrix.paired_valid_area.hectares == pytest.approx(90)
    assert matrix.rows[1].transitions[6].area.hectares == pytest.approx(2.5)
    assert matrix.rows[1].transitions[6].area.square_kilometres == pytest.approx(
        0.025
    )
    assert important[0].source_class_name == "Bare ground"
    assert important[0].target_class_name == "Built area"
    assert important[0].area.hectares == pytest.approx(3)
    assert conversion_area_m2 == pytest.approx(67_000)


def test_persistence_requires_multiple_observations_and_resamples_to_common_grid(
    monkeypatch,
) -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    observations = MagicMock()
    selected_labels = MagicMock()
    count = MagicMock()
    count.setDefaultProjection.return_value = count
    selected_labels.count.return_value = count
    observations.select.return_value = selected_labels
    support_collection = MagicMock()
    observations.map.return_value = support_collection
    support_sum = MagicMock()
    support_sum.setDefaultProjection.return_value = support_sum
    support_collection.sum.return_value = support_sum
    support_fraction = MagicMock()
    support_sum.divide.return_value = support_fraction
    count.gte.return_value = MagicMock()
    support_fraction.gte.return_value = MagicMock()
    persistent_native = MagicMock()
    count.gte.return_value.And.return_value = persistent_native
    persistent_average = MagicMock()
    persistent_native.reduceResolution.return_value = persistent_average
    persistent_on_grid = MagicMock()
    persistent_average.setDefaultProjection.return_value = persistent_on_grid
    persistent_mask = MagicMock()
    persistent_on_grid.gte.return_value = persistent_mask
    reducer = MagicMock()
    monkeypatch.setattr(
        change_detection_service.ee.Reducer,
        "mean",
        Mock(return_value=reducer),
    )

    persistent, fraction = change_detection_service._persistence_condition(
        observations,
        Mock(),
        request.change_detection,
    )

    assert persistent is persistent_mask
    assert fraction is support_fraction
    count.gte.assert_called_once_with(3)
    support_fraction.gte.assert_called_once_with(0.6)
    persistent_native.reduceResolution.assert_called_once_with(
        reducer=reducer,
        maxPixels=16,
    )
    persistent_average.setDefaultProjection.assert_called_once_with(
        crs="SR-ORG:6974",
        scale=20,
    )
    persistent_on_grid.gte.assert_called_once_with(0.5)


def test_evidence_strength_is_ordinal_and_requires_a_candidate_change() -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    assessment = change_detection_service._evidence_assessment(
        data_available=True,
        observation_quality=True,
        persistent_change=True,
        indicators_agree=True,
        seasonal_windows_match=True,
        has_candidate_change=True,
        parameters=request.change_detection,
    )
    no_candidate = change_detection_service._evidence_assessment(
        data_available=True,
        observation_quality=True,
        persistent_change=False,
        indicators_agree=False,
        seasonal_windows_match=True,
        has_candidate_change=False,
        parameters=request.change_detection,
    )

    assert assessment.strength == "strong"
    assert sum(factor.met for factor in assessment.factors) == 5
    assert no_candidate.strength == "insufficient evidence"
    assert "not a statistical probability" in assessment.interpretation


def _period_quality_summary(period_name: str, year: int) -> SimpleNamespace:
    return SimpleNamespace(
        period=period_name,
        start_date=date(year, 1, 1),
        end_date=date(year, 3, 31),
        candidate_observation_count=4,
        first_observation_date=date(year, 1, 5),
        last_observation_date=date(year, 3, 25),
        mean_source_cloud_cover_percent=12,
        valid_coverage_percent=90,
        mean_contributing_observations_per_valid_pixel=2.5,
    )


def _period_products(period_name: str, year: int) -> SimpleNamespace:
    return SimpleNamespace(
        summary=_period_quality_summary(period_name, year),
        mean_probability_image=MagicMock(),
        modal_label=MagicMock(),
        quality_filtered_collection=MagicMock(),
    )


def _sentinel_metadata(year: int) -> SimpleNamespace:
    return SimpleNamespace(
        start_date=date(year, 1, 1),
        end_date=date(year, 3, 31),
        available_image_count=4,
        first_observation_date=date(year, 1, 4),
        last_observation_date=date(year, 3, 26),
        mean_scene_cloud_cover_percent=16,
        valid_coverage_percent=90,
        mean_valid_observations_per_pixel=2.5,
        warnings=[],
    )


def test_change_engine_combines_synthetic_indicator_and_persistence_summaries(
    monkeypatch,
) -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)
    baseline_ndvi = MagicMock()
    comparison_ndvi = MagicMock()
    ndvi_change = MagicMock()
    comparison_ndvi.subtract.return_value = ndvi_change
    ndvi_change.rename.return_value = ndvi_change
    baseline_ndbi = MagicMock()
    comparison_ndbi = MagicMock()
    ndbi_change = MagicMock()
    comparison_ndbi.subtract.return_value = ndbi_change
    ndbi_change.rename.return_value = ndbi_change
    ndvi_change.lte.return_value = MagicMock()
    ndbi_change.gte.return_value = MagicMock()

    baseline_probabilities = MagicMock()
    comparison_probabilities = MagicMock()
    baseline_tree = MagicMock()
    comparison_tree = MagicMock()
    baseline_built = MagicMock()
    comparison_built = MagicMock()
    baseline_probabilities.select.side_effect = {
        "trees": baseline_tree,
        "built": baseline_built,
    }.get
    comparison_probabilities.select.side_effect = {
        "trees": comparison_tree,
        "built": comparison_built,
    }.get
    tree_change = MagicMock()
    comparison_tree.subtract.return_value = tree_change
    tree_change.rename.return_value = tree_change
    tree_change.lte.return_value = MagicMock()
    built_change = MagicMock()
    comparison_built.subtract.return_value = built_change
    built_change.rename.return_value = built_change
    built_change.gte.return_value = MagicMock()
    baseline_vegetation = MagicMock()
    comparison_vegetation = MagicMock()
    vegetation_change = MagicMock()
    comparison_vegetation.subtract.return_value = vegetation_change
    vegetation_change.rename.return_value = vegetation_change
    vegetation_change.lte.return_value = MagicMock()

    monkeypatch.setattr(
        change_detection_service,
        "calculate_ndvi",
        Mock(side_effect=[baseline_ndvi, comparison_ndvi]),
    )
    monkeypatch.setattr(
        change_detection_service,
        "calculate_ndbi",
        Mock(side_effect=[baseline_ndbi, comparison_ndbi]),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_on_change_grid",
        Mock(side_effect=lambda image, _: image),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_sum_probability_bands",
        Mock(
            side_effect=[
                baseline_vegetation,
                comparison_vegetation,
                MagicMock(),
            ]
        ),
    )
    persistence = Mock(
        side_effect=[
            (MagicMock(), MagicMock()),
            (MagicMock(), MagicMock()),
        ]
    )
    monkeypatch.setattr(
        change_detection_service,
        "_persistence_condition",
        persistence,
    )
    monkeypatch.setattr(
        change_detection_service,
        "_reduce_region",
        Mock(
            return_value={
                "ndvi_change_mean": -0.21,
                "tree_probability_change_mean": -0.18,
                "vegetation_probability_change_mean": -0.16,
                "ndbi_change_mean": 0.19,
                "built_probability_change_mean": 0.22,
            }
        ),
    )
    monkeypatch.setattr(
        change_detection_service.ee.Reducer,
        "mean",
        Mock(return_value=MagicMock()),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_area_statistics",
        Mock(
            return_value={
                "vegetation_common_valid_m2": 1_000_000,
                "urban_common_valid_m2": 1_000_000,
                "possible_vegetation_decline_m2": 1_000_000,
                "vegetation_indicator_agreement_m2": 500_000,
                "persistent_vegetation_loss_m2": 250_000,
                "potential_urban_expansion_m2": 200_000,
                "persistent_urban_expansion_m2": 50_000,
            }
        ),
    )
    monkeypatch.setattr(
        change_detection_service,
        "_transition_matrix",
        Mock(return_value=(None, [], None)),
    )
    map_layer = ChangeMapLayer(
        tile_url_template="https://earthengine.example/change/{z}/{x}/{y}",
        visualization_min=-0.5,
        visualization_max=0.5,
        palette=["#000000", "#ffffff"],
        attribution="Synthetic test layer",
    )
    map_builder = Mock(return_value=map_layer)
    monkeypatch.setattr(change_detection_service, "_create_map_layer", map_builder)

    baseline_products = _period_products("baseline", 2022)
    baseline_products.mean_probability_image = baseline_probabilities
    comparison_products = _period_products("comparison", 2023)
    comparison_products.mean_probability_image = comparison_probabilities
    dynamic_world = SimpleNamespace(
        response=SimpleNamespace(warnings=[]),
        baseline=baseline_products,
        comparison=comparison_products,
    )
    result = change_detection_service.analyze_environmental_change(
        request=request,
        geometry=MagicMock(),
        baseline_sentinel_composite=MagicMock(),
        comparison_sentinel_composite=MagicMock(),
        baseline_sentinel_metadata=_sentinel_metadata(2022),
        comparison_sentinel_metadata=_sentinel_metadata(2023),
        dynamic_world=dynamic_world,
        seasonal_windows_match=True,
    )

    assert result.status == "available"
    assert result.vegetation.interpretation == "possible persistent vegetation loss"
    assert result.vegetation.mean_ndvi_change == pytest.approx(-0.21)
    assert result.vegetation.persistent_loss_area.hectares == pytest.approx(25)
    assert (
        result.vegetation.persistent_share_of_decline_area_percent
        == pytest.approx(25)
    )
    assert result.urban.interpretation == "potential built-up expansion"
    assert result.urban.potential_expansion_area.square_kilometres == pytest.approx(
        0.2
    )
    assert result.urban.evidence.strength == "strong"
    assert result.transition_matrix is None
    assert "not a calibrated probability" in result.interpretation_note
    ndvi_change.lte.assert_called_once_with(-0.15)
    ndbi_change.gte.assert_called_once_with(0.15)
    comparison_built.subtract.assert_called_once_with(baseline_built)
    built_change.rename.assert_called_once_with("built_probability_change")
    built_change.gte.assert_called_once_with(0.15)
    assert persistence.call_count == 2
    assert map_builder.call_count == 6
