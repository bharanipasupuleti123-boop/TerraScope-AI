from datetime import date
from unittest.mock import MagicMock, Mock

import pytest

from app.schemas.analysis import EnvironmentalIndexThresholds, ObservationPeriod
from app.services import analysis_service


class FakeImage:
    def __init__(self, bands: dict[str, list[float]], masks=None) -> None:
        self.bands = {name: list(values) for name, values in bands.items()}
        self.masks = {
            name: list(masks[name]) if masks and name in masks else [True] * len(values)
            for name, values in self.bands.items()
        }

    def select(self, name: str) -> "FakeImage":
        return FakeImage({name: self.bands[name]}, {name: self.masks[name]})

    def toFloat(self) -> "FakeImage":
        return self

    def _binary(self, other, operation) -> "FakeImage":
        name, values = next(iter(self.bands.items()))
        own_mask = self.masks[name]
        if isinstance(other, FakeImage):
            other_name, other_values = next(iter(other.bands.items()))
            other_mask = other.masks[other_name]
        else:
            other_values = [other] * len(values)
            other_mask = [True] * len(values)
        return FakeImage(
            {name: [operation(left, right) for left, right in zip(values, other_values)]},
            {name: [left and right for left, right in zip(own_mask, other_mask)]},
        )

    def add(self, other) -> "FakeImage":
        return self._binary(other, lambda left, right: left + right)

    def subtract(self, other) -> "FakeImage":
        return self._binary(other, lambda left, right: left - right)

    def divide(self, other) -> "FakeImage":
        return self._binary(other, lambda left, right: left / right)

    def eq(self, value) -> "FakeImage":
        return self._binary(value, lambda left, right: left == right)

    def neq(self, value) -> "FakeImage":
        return self._binary(value, lambda left, right: left != right)

    def where(self, test: "FakeImage", value) -> "FakeImage":
        name, values = next(iter(self.bands.items()))
        test_name, test_values = next(iter(test.bands.items()))
        test_mask = test.masks[test_name]
        result = [
            value if condition else current
            for current, condition in zip(values, test_values)
        ]
        mask = [
            current_mask and test_pixel_mask
            for current_mask, test_pixel_mask in zip(self.masks[name], test_mask)
        ]
        return FakeImage({name: result}, {name: mask})

    def updateMask(self, mask: "FakeImage") -> "FakeImage":
        name, values = next(iter(self.bands.items()))
        mask_values = next(iter(mask.bands.values()))
        return FakeImage(
            {name: values},
            {
                name: [
                    current and bool(extra)
                    for current, extra in zip(self.masks[name], mask_values)
                ]
            },
        )

    def rename(self, name: str) -> "FakeImage":
        old_name, values = next(iter(self.bands.items()))
        return FakeImage({name: values}, {name: self.masks[old_name]})


INDEX_INPUT = FakeImage(
    {
        "B8": [8.0, 0.0, 9.0, 3.0],
        "B4": [2.0, 0.0, 1.0, 1.0],
        "B11": [4.0, 0.0, 3.0, 2.0],
    },
    {
        "B8": [True, True, False, True],
        "B4": [True, True, True, True],
        "B11": [True, True, True, True],
    },
)


@pytest.mark.parametrize(
    ("calculate", "name", "expected"),
    [
        ("calculate_ndvi", "NDVI", [0.6, 0.0, 0.8, 0.5]),
        ("calculate_ndbi", "NDBI", [-1 / 3, 0.0, -0.5, -0.2]),
        ("calculate_ndmi", "NDMI", [1 / 3, 0.0, 0.5, 0.2]),
    ],
)
def test_index_functions_use_expected_formulas_and_preserve_masks(
    calculate: str,
    name: str,
    expected: list[float],
) -> None:
    result = getattr(analysis_service, calculate)(INDEX_INPUT)

    assert list(result.bands) == [name]
    actual_values = result.bands[name]
    actual_mask = result.masks[name]
    assert actual_values[0] == pytest.approx(expected[0])
    assert actual_values[1] == 0
    assert actual_values[2] == pytest.approx(expected[2])
    assert actual_values[3] == pytest.approx(expected[3])
    assert actual_mask == [True, False, False, True]


def _mock_index_image(name: str, values: dict[str, float] | None = None) -> MagicMock:
    image = MagicMock()
    image.reduceRegion.return_value.getInfo.return_value = values or {
        f"{name}_mean": 0.25,
        f"{name}_median": 0.2,
        f"{name}_min": -0.4,
        f"{name}_max": 0.8,
        f"{name}_count": 12,
    }
    tile_image = MagicMock()
    image.visualize.return_value = tile_image
    tile_image.getMapId.return_value = {
        "tile_fetcher": MagicMock(
            url_format=f"https://earthengine.example/{name}/tiles/{{z}}/{{x}}/{{y}}"
        )
    }
    threshold_image = MagicMock()
    threshold_result = MagicMock()
    threshold_result.reduceRegion.return_value.getInfo.return_value = {
        "above_threshold": 0.4
    }
    threshold_image.rename.return_value = threshold_result
    image.gt.return_value = threshold_image
    return image


def _configure_index_analysis_mocks(monkeypatch, baseline, comparison) -> None:
    reducer = MagicMock()
    reducer.combine.return_value = reducer
    for statistic in ("mean", "median", "min", "max", "count"):
        monkeypatch.setattr(
            analysis_service.ee.Reducer,
            statistic,
            Mock(return_value=reducer),
        )
    monkeypatch.setattr(
        analysis_service,
        "calculate_environmental_indices",
        Mock(side_effect=[baseline, comparison]),
    )


def _periods() -> tuple[ObservationPeriod, ObservationPeriod]:
    return (
        ObservationPeriod(start_date=date(2022, 1, 1), end_date=date(2022, 3, 31)),
        ObservationPeriod(start_date=date(2023, 1, 1), end_date=date(2023, 3, 31)),
    )


def test_index_comparison_returns_stats_maps_and_trend_ready_points(monkeypatch) -> None:
    names = ("NDVI", "NDBI", "NDMI")
    baseline = {name: _mock_index_image(name) for name in names}
    comparison = {name: _mock_index_image(name) for name in names}
    _configure_index_analysis_mocks(monkeypatch, baseline, comparison)
    baseline_period, comparison_period = _periods()
    geometry = MagicMock()

    results = analysis_service.calculate_index_comparisons(
        MagicMock(),
        MagicMock(),
        geometry,
        baseline_period,
        comparison_period,
        EnvironmentalIndexThresholds(),
    )

    assert [result.name for result in results] == list(names)
    ndvi = results[0]
    assert ndvi.formula == "(B8 - B4) / (B8 + B4)"
    assert ndvi.units == "unitless"
    assert ndvi.configured_threshold is None
    assert ndvi.baseline.statistics.mean == pytest.approx(0.25)
    assert ndvi.baseline.statistics.valid_pixel_count == 12
    assert "{z}/{x}/{y}" in ndvi.baseline.map_layer.tile_url_template
    assert len(ndvi.trend_points) == 2
    assert ndvi.trend_points[0].period == "baseline"
    assert ndvi.trend_points[0].window_midpoint_date == date(2022, 2, 14)
    assert ndvi.trend_points[0].mean_value == pytest.approx(0.25)
    assert ndvi.trend_points[1].period == "comparison"


def test_configured_threshold_reports_share_without_classifying_pixels(monkeypatch) -> None:
    names = ("NDVI", "NDBI", "NDMI")
    baseline = {name: _mock_index_image(name) for name in names}
    comparison = {name: _mock_index_image(name) for name in names}
    _configure_index_analysis_mocks(monkeypatch, baseline, comparison)
    baseline_period, comparison_period = _periods()

    results = analysis_service.calculate_index_comparisons(
        MagicMock(),
        MagicMock(),
        MagicMock(),
        baseline_period,
        comparison_period,
        EnvironmentalIndexThresholds(ndvi=0.35),
    )

    ndvi = results[0]
    assert ndvi.configured_threshold == pytest.approx(0.35)
    assert (
        ndvi.baseline.threshold_measurement.share_above_threshold_percent
        == pytest.approx(40)
    )
    assert "not a validated land-cover classification" in (
        ndvi.baseline.threshold_measurement.purpose
    )
    assert results[1].configured_threshold is None


def test_zero_valid_pixels_return_empty_statistics_with_warning(monkeypatch) -> None:
    names = ("NDVI", "NDBI", "NDMI")
    baseline = {
        name: _mock_index_image(
            name,
            {"NDVI_count": 0} if name == "NDVI" else None,
        )
        for name in names
    }
    comparison = {name: _mock_index_image(name) for name in names}
    _configure_index_analysis_mocks(monkeypatch, baseline, comparison)
    baseline_period, comparison_period = _periods()

    results = analysis_service.calculate_index_comparisons(
        MagicMock(),
        MagicMock(),
        MagicMock(),
        baseline_period,
        comparison_period,
        EnvironmentalIndexThresholds(),
    )

    ndvi_baseline = results[0].baseline
    assert ndvi_baseline.statistics.valid_pixel_count == 0
    assert ndvi_baseline.statistics.mean is None
    assert ndvi_baseline.warnings == [
        "No valid NDVI pixels are available for this period."
    ]
