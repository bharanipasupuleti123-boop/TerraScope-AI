from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Literal

import ee

from app.schemas.analysis import (
    EnvironmentalIndexThresholds,
    ObservationPeriod,
)
from app.schemas.indices import (
    EnvironmentalIndexComparison,
    IndexMapLayer,
    IndexPeriodResult,
    IndexStatistics,
    IndexThresholdMeasurement,
    IndexTrendPoint,
)
from app.services.satellite_grid import (
    MAX_PIXELS,
    OUTPUT_CRS,
    OUTPUT_RESOLUTION_METERS,
)

INDEX_VISUALIZATION_MIN = -1.0
INDEX_VISUALIZATION_MAX = 1.0
INDEX_MAP_ATTRIBUTION = "Sentinel-2 © Copernicus; map service © Google Earth Engine"
THRESHOLD_MEASUREMENT_PURPOSE = (
    "Exploratory share of valid index pixels greater than the caller-supplied "
    "threshold; not a validated land-cover classification."
)


@dataclass(frozen=True)
class _IndexDefinition:
    name: Literal["NDVI", "NDBI", "NDMI"]
    numerator_band: str
    denominator_band: str
    formula: str
    palette: tuple[str, ...]


_INDEX_DEFINITIONS = (
    _IndexDefinition(
        name="NDVI",
        numerator_band="B8",
        denominator_band="B4",
        formula="(B8 - B4) / (B8 + B4)",
        palette=("#8c510a", "#dfc27d", "#f6e8c3", "#c7eae5", "#80cdc1", "#01665e"),
    ),
    _IndexDefinition(
        name="NDBI",
        numerator_band="B11",
        denominator_band="B8",
        formula="(B11 - B8) / (B11 + B8)",
        palette=("#2166ac", "#f7f7f7", "#b2182b"),
    ),
    _IndexDefinition(
        name="NDMI",
        numerator_band="B8",
        denominator_band="B11",
        formula="(B8 - B11) / (B8 + B11)",
        palette=("#a6611a", "#f5f5f5", "#018571"),
    ),
)


class IndexAnalysisError(Exception):
    """Raised when Earth Engine returns unusable index results."""


def _normalized_difference(
    image: ee.Image,
    numerator_band: str,
    denominator_band: str,
    output_name: str,
) -> ee.Image:
    numerator_input = image.select(numerator_band).toFloat()
    denominator_input = image.select(denominator_band).toFloat()
    denominator = numerator_input.add(denominator_input)
    valid_denominator = denominator.neq(0)
    safe_denominator = denominator.where(valid_denominator.eq(0), 1)

    return (
        numerator_input.subtract(denominator_input)
        .divide(safe_denominator)
        .updateMask(valid_denominator)
        .rename(output_name)
    )


def calculate_ndvi(image: ee.Image) -> ee.Image:
    return _normalized_difference(image, "B8", "B4", "NDVI")


def calculate_ndbi(image: ee.Image) -> ee.Image:
    return _normalized_difference(image, "B11", "B8", "NDBI")


def calculate_ndmi(image: ee.Image) -> ee.Image:
    return _normalized_difference(image, "B8", "B11", "NDMI")


def calculate_environmental_indices(image: ee.Image) -> dict[str, ee.Image]:
    return {
        "NDVI": calculate_ndvi(image),
        "NDBI": calculate_ndbi(image),
        "NDMI": calculate_ndmi(image),
    }


def _summary_reducer() -> ee.Reducer:
    reducer = ee.Reducer.mean()
    for statistic_reducer in (
        ee.Reducer.median(),
        ee.Reducer.min(),
        ee.Reducer.max(),
        ee.Reducer.count(),
    ):
        reducer = reducer.combine(
            reducer2=statistic_reducer,
            sharedInputs=True,
        )
    return reducer


def _read_statistic(
    values: dict[str, object],
    key: str,
    *,
    required: bool,
) -> float | None:
    value = values.get(key)
    if value is None and not required:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IndexAnalysisError("Earth Engine returned incomplete index statistics.")
    number = float(value)
    if not isfinite(number):
        raise IndexAnalysisError("Earth Engine returned non-finite index statistics.")
    return number


def _summarize_index(
    image: ee.Image,
    index_name: str,
    geometry: ee.Geometry,
) -> IndexStatistics:
    values = (
        image.reduceRegion(
            reducer=_summary_reducer(),
            geometry=geometry,
            crs=OUTPUT_CRS,
            scale=OUTPUT_RESOLUTION_METERS,
            maxPixels=MAX_PIXELS,
        )
        .getInfo()
    )
    if not isinstance(values, dict):
        raise IndexAnalysisError("Earth Engine returned invalid index statistics.")

    count = _read_statistic(values, f"{index_name}_count", required=False)
    valid_pixel_count = int(count or 0)
    if valid_pixel_count <= 0:
        return IndexStatistics(
            mean=None,
            median=None,
            minimum=None,
            maximum=None,
            valid_pixel_count=0,
        )

    return IndexStatistics(
        mean=_read_statistic(values, f"{index_name}_mean", required=True),
        median=_read_statistic(values, f"{index_name}_median", required=True),
        minimum=_read_statistic(values, f"{index_name}_min", required=True),
        maximum=_read_statistic(values, f"{index_name}_max", required=True),
        valid_pixel_count=valid_pixel_count,
    )


def _threshold_measurement(
    image: ee.Image,
    threshold: float | None,
    geometry: ee.Geometry,
    statistics: IndexStatistics,
) -> IndexThresholdMeasurement | None:
    if threshold is None:
        return None
    if statistics.valid_pixel_count == 0:
        return IndexThresholdMeasurement(
            threshold=threshold,
            share_above_threshold_percent=None,
            purpose=THRESHOLD_MEASUREMENT_PURPOSE,
        )

    share = (
        image.gt(threshold)
        .rename("above_threshold")
        .reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=geometry,
            crs=OUTPUT_CRS,
            scale=OUTPUT_RESOLUTION_METERS,
            maxPixels=MAX_PIXELS,
        )
        .getInfo()
    )
    if not isinstance(share, dict):
        raise IndexAnalysisError("Earth Engine returned invalid threshold statistics.")

    fraction = _read_statistic(
        share,
        "above_threshold",
        required=False,
    )
    if fraction is None:
        percent = None
    elif not 0 <= fraction <= 1:
        raise IndexAnalysisError("Earth Engine returned out-of-range threshold statistics.")
    else:
        percent = fraction * 100

    return IndexThresholdMeasurement(
        threshold=threshold,
        share_above_threshold_percent=percent,
        purpose=THRESHOLD_MEASUREMENT_PURPOSE,
    )


def _period_midpoint(period: ObservationPeriod) -> date:
    return period.start_date + (period.end_date - period.start_date) // 2


def _period_result(
    image: ee.Image,
    definition: _IndexDefinition,
    period: ObservationPeriod,
    period_name: Literal["baseline", "comparison"],
    geometry: ee.Geometry,
    threshold: float | None,
) -> IndexPeriodResult:
    statistics = _summarize_index(image, definition.name, geometry)
    warnings = (
        [f"No valid {definition.name} pixels are available for this period."]
        if statistics.valid_pixel_count == 0
        else []
    )
    visualization = image.visualize(
        min=INDEX_VISUALIZATION_MIN,
        max=INDEX_VISUALIZATION_MAX,
        palette=list(definition.palette),
    )
    map_id = visualization.getMapId()
    tile_fetcher = map_id.get("tile_fetcher")
    tile_url_template = getattr(tile_fetcher, "url_format", None)
    if not isinstance(tile_url_template, str) or not tile_url_template:
        raise IndexAnalysisError("Earth Engine did not return an index map tile URL.")

    return IndexPeriodResult(
        period=period_name,
        start_date=period.start_date,
        end_date=period.end_date,
        window_midpoint_date=_period_midpoint(period),
        statistics=statistics,
        map_layer=IndexMapLayer(
            tile_url_template=tile_url_template,
            visualization_min=INDEX_VISUALIZATION_MIN,
            visualization_max=INDEX_VISUALIZATION_MAX,
            palette=list(definition.palette),
            attribution=INDEX_MAP_ATTRIBUTION,
        ),
        threshold_measurement=_threshold_measurement(
            image,
            threshold,
            geometry,
            statistics,
        ),
        warnings=warnings,
    )


def calculate_index_comparisons(
    baseline_composite: ee.Image,
    comparison_composite: ee.Image,
    geometry: ee.Geometry,
    baseline_period: ObservationPeriod,
    comparison_period: ObservationPeriod,
    thresholds: EnvironmentalIndexThresholds,
) -> list[EnvironmentalIndexComparison]:
    baseline_indices = calculate_environmental_indices(baseline_composite)
    comparison_indices = calculate_environmental_indices(comparison_composite)
    comparisons: list[EnvironmentalIndexComparison] = []

    for definition in _INDEX_DEFINITIONS:
        threshold = getattr(thresholds, definition.name.lower())
        baseline = _period_result(
            baseline_indices[definition.name],
            definition,
            baseline_period,
            "baseline",
            geometry,
            threshold,
        )
        comparison = _period_result(
            comparison_indices[definition.name],
            definition,
            comparison_period,
            "comparison",
            geometry,
            threshold,
        )
        trend_points = [
            IndexTrendPoint(
                period=result.period,
                window_midpoint_date=result.window_midpoint_date,
                mean_value=result.statistics.mean,
                valid_pixel_count=result.statistics.valid_pixel_count,
            )
            for result in (baseline, comparison)
        ]
        comparisons.append(
            EnvironmentalIndexComparison(
                name=definition.name,
                formula=definition.formula,
                units="unitless",
                visualization_min=INDEX_VISUALIZATION_MIN,
                visualization_max=INDEX_VISUALIZATION_MAX,
                palette=list(definition.palette),
                configured_threshold=threshold,
                baseline=baseline,
                comparison=comparison,
                trend_points=trend_points,
            )
        )

    return comparisons
