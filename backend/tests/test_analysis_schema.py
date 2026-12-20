from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.analyses import AnalysisRequest
from app.schemas.analysis import SatelliteRetrievalRequest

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


def test_satellite_request_accepts_valid_area_and_periods() -> None:
    request = SatelliteRetrievalRequest.model_validate(VALID_REQUEST)

    assert request.baseline_period.start_date.isoformat() == "2022-01-01"
    assert request.comparison_period.end_date.isoformat() == "2023-03-31"
    assert request.area_of_interest.type == "Polygon"
    assert request.thresholds.ndvi is None
    assert request.thresholds.ndbi is None
    assert request.thresholds.ndmi is None
    assert request.dynamic_world_quality.max_scene_cloud_cover_percent == 35
    assert request.dynamic_world_quality.minimum_top1_probability == 0.5
    assert request.change_detection.ndvi_decline_threshold == 0.15
    assert request.change_detection.minimum_persistent_observations == 3


def test_analysis_request_accepts_selected_modules_and_independent_dates() -> None:
    request = AnalysisRequest.model_validate(
        {
            "area_of_interest": VALID_REQUEST["area_of_interest"],
            "baseline_start_date": "2022-01-01",
            "baseline_end_date": "2022-03-31",
            "comparison_start_date": "2023-01-01",
            "comparison_end_date": "2023-03-31",
            "requested_analysis_modules": ["indices", "change_detection"],
        }
    )

    assert request.requested_analysis_modules == ["indices", "change_detection"]
    assert request.baseline_period().start_date.isoformat() == "2022-01-01"
    assert request.comparison_period().end_date.isoformat() == "2023-03-31"


@pytest.mark.parametrize(
    "dates",
    [
        {
            "baseline_start_date": "2022-04-01",
            "baseline_end_date": "2022-03-31",
            "comparison_start_date": "2023-01-01",
            "comparison_end_date": "2023-03-31",
        },
        {
            "baseline_start_date": "2022-01-01",
            "baseline_end_date": "2023-01-01",
            "comparison_start_date": "2023-01-01",
            "comparison_end_date": "2023-03-31",
        },
    ],
)
def test_analysis_request_rejects_reversed_or_overlapping_periods(
    dates: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(
            {
                "area_of_interest": VALID_REQUEST["area_of_interest"],
                **dates,
            }
        )


def test_analysis_request_rejects_future_comparison_period() -> None:
    future_date = (date.today() + timedelta(days=1)).isoformat()

    with pytest.raises(ValidationError, match="cannot end in the future"):
        AnalysisRequest.model_validate(
            {
                "area_of_interest": VALID_REQUEST["area_of_interest"],
                "baseline_start_date": "2022-01-01",
                "baseline_end_date": "2022-03-31",
                "comparison_start_date": future_date,
                "comparison_end_date": future_date,
            }
        )


def test_analysis_request_rejects_empty_or_duplicate_modules() -> None:
    shared = {
        "area_of_interest": VALID_REQUEST["area_of_interest"],
        "baseline_start_date": "2022-01-01",
        "baseline_end_date": "2022-03-31",
        "comparison_start_date": "2023-01-01",
        "comparison_end_date": "2023-03-31",
    }

    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(
            {**shared, "requested_analysis_modules": []}
        )
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        AnalysisRequest.model_validate(
            {
                **shared,
                "requested_analysis_modules": ["indices", "indices"],
            }
        )


def test_analysis_request_rejects_aoi_larger_than_configured_limit() -> None:
    large_aoi = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    }

    with pytest.raises(ValidationError, match="exceeds the 10000 km"):
        AnalysisRequest.model_validate(
            {
                "area_of_interest": large_aoi,
                "baseline_start_date": "2022-01-01",
                "baseline_end_date": "2022-03-31",
                "comparison_start_date": "2023-01-01",
                "comparison_end_date": "2023-03-31",
            }
        )


def test_satellite_request_rejects_out_of_range_coordinates() -> None:
    invalid_request = {
        **VALID_REQUEST,
        "area_of_interest": {
            "type": "Polygon",
            "coordinates": [
                [[181, 37], [179, 37], [179, 38], [181, 37]],
            ],
        },
    }

    with pytest.raises(ValidationError):
        SatelliteRetrievalRequest.model_validate(invalid_request)


def test_satellite_request_rejects_unclosed_polygon_ring() -> None:
    invalid_request = {
        **VALID_REQUEST,
        "area_of_interest": {
            "type": "Polygon",
            "coordinates": [[[1, 1], [2, 1], [2, 2], [1, 2]]],
        },
    }

    with pytest.raises(ValidationError, match="Polygon rings must be closed"):
        SatelliteRetrievalRequest.model_validate(invalid_request)


def test_satellite_request_rejects_self_intersecting_polygon() -> None:
    invalid_request = {
        **VALID_REQUEST,
        "area_of_interest": {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 1], [0, 1], [1, 0], [0, 0]]],
        },
    }

    with pytest.raises(ValidationError, match="not a valid polygon"):
        SatelliteRetrievalRequest.model_validate(invalid_request)


def test_satellite_request_rejects_reversed_period_dates() -> None:
    invalid_request = {
        **VALID_REQUEST,
        "baseline_period": {
            "start_date": "2022-04-01",
            "end_date": "2022-03-31",
        },
    }

    with pytest.raises(ValidationError, match="start_date must be on or before end_date"):
        SatelliteRetrievalRequest.model_validate(invalid_request)


def test_satellite_request_rejects_overlapping_periods() -> None:
    invalid_request = {
        **VALID_REQUEST,
        "comparison_period": {
            "start_date": "2022-03-31",
            "end_date": "2023-03-31",
        },
    }

    with pytest.raises(ValidationError, match="baseline_period must end before"):
        SatelliteRetrievalRequest.model_validate(invalid_request)


def test_satellite_request_rejects_threshold_outside_index_range() -> None:
    invalid_request = {**VALID_REQUEST, "thresholds": {"ndvi": 1.1}}

    with pytest.raises(ValidationError):
        SatelliteRetrievalRequest.model_validate(invalid_request)


@pytest.mark.parametrize(
    "quality_options",
    [
        {"max_scene_cloud_cover_percent": 100.1},
        {"minimum_top1_probability": -0.01},
        {"minimum_top1_probability": 1.01},
    ],
)
def test_satellite_request_rejects_invalid_dynamic_world_quality_options(
    quality_options: dict[str, float],
) -> None:
    invalid_request = {
        **VALID_REQUEST,
        "dynamic_world_quality": quality_options,
    }

    with pytest.raises(ValidationError):
        SatelliteRetrievalRequest.model_validate(invalid_request)


@pytest.mark.parametrize(
    "change_detection",
    [
        {"ndvi_decline_threshold": 0},
        {"built_probability_increase_threshold": 1.1},
        {"minimum_persistent_observations": 1},
        {"minimum_persistence_fraction": 1.1},
    ],
)
def test_satellite_request_rejects_invalid_change_detection_parameters(
    change_detection: dict[str, float | int],
) -> None:
    invalid_request = {
        **VALID_REQUEST,
        "change_detection": change_detection,
    }

    with pytest.raises(ValidationError):
        SatelliteRetrievalRequest.model_validate(invalid_request)
