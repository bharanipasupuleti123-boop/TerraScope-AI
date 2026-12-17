import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import ee

from app.schemas.analysis import (
    DynamicWorldQualityOptions,
    ObservationPeriod,
    SatelliteRetrievalRequest,
)
from app.schemas.indices import PeriodName
from app.schemas.land_cover import (
    DYNAMIC_WORLD_CLASS_NAMES,
    DynamicWorldClassSummary,
    DynamicWorldComparisonResponse,
    DynamicWorldPeriodSummary,
    LandCoverMapLayer,
    PossibleLandCoverTransition,
)
from app.services.earth_engine_service import initialize_earth_engine
from app.services.satellite_grid import (
    DYNAMIC_WORLD_RESOLUTION_METERS,
    MAX_PIXELS,
    OUTPUT_CRS,
)

DYNAMIC_WORLD_DATASET = "GOOGLE/DYNAMICWORLD/V1"
SOURCE_SENTINEL_2_DATASET = "COPERNICUS/S2_HARMONIZED"
PROBABILITY_BANDS = [
    "water",
    "trees",
    "grass",
    "flooded_vegetation",
    "crops",
    "shrub_and_scrub",
    "built",
    "bare",
    "snow_and_ice",
]
CLASS_NAMES = list(DYNAMIC_WORLD_CLASS_NAMES)
CLASS_PALETTE = [
    "#419BDF",
    "#397D49",
    "#88B053",
    "#7A87C6",
    "#E49635",
    "#DFC35A",
    "#C4281B",
    "#A59B8F",
    "#B39FE1",
]
VEGETATION_CLASS_IDS = (1, 2, 3, 4, 5)
BUILT_CLASS_ID = 6
MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD = 3
LOW_COVERAGE_WARNING_THRESHOLD_PERCENT = 80.0
MAP_ATTRIBUTION = (
    "Dynamic World is produced for the Dynamic World Project by Google in "
    "partnership with National Geographic Society and the World Resources "
    "Institute. Contains modified Copernicus Sentinel data."
)
PROBABILITY_INTERPRETATION_NOTE = (
    "Dynamic World values are model class probabilities, not calibrated "
    "accuracy guarantees. Per-observation pixels whose top-1 class probability "
    "is below the configured selection threshold are excluded; reported class "
    "probabilities and expected areas summarize the remaining observations. "
    "Mean top-class probability is calculated from the maximum class probability "
    "in the period-mean probability composite."
)
TRANSITION_INTERPRETATION_NOTE = (
    "Possible transitions compare the modal Dynamic World label in each period "
    "after the configured quality filters. A vegetation-to-built transition is "
    "not proof of deforestation, illegal construction, intent, or cause."
)
TOP_CLASS_PROBABILITY_PALETTE = [
    "#fff7ec",
    "#fdbb84",
    "#e34a33",
    "#7f0000",
]


class LandCoverAnalysisError(Exception):
    """Raised when Earth Engine returns invalid Dynamic World analysis data."""


@dataclass(frozen=True)
class _PeriodResult:
    summary: DynamicWorldPeriodSummary | None
    modal_label: ee.Image | None
    warnings: list[str]
    mean_probability_image: ee.Image | None = None
    quality_filtered_collection: ee.ImageCollection | None = None


@dataclass(frozen=True)
class DynamicWorldPeriodProducts:
    summary: DynamicWorldPeriodSummary
    mean_probability_image: ee.Image
    modal_label: ee.Image
    quality_filtered_collection: ee.ImageCollection


@dataclass(frozen=True)
class DynamicWorldAnalysisResult:
    response: DynamicWorldComparisonResponse
    baseline: DynamicWorldPeriodProducts | None
    comparison: DynamicWorldPeriodProducts | None


def _mask_low_top1_probability(
    image: ee.Image,
    minimum_top1_probability: float,
) -> ee.Image:
    top1_probability = image.select(PROBABILITY_BANDS).reduce(ee.Reducer.max())
    return image.updateMask(top1_probability.gte(minimum_top1_probability))


def _timestamp_to_date(timestamp: Any) -> date | None:
    if timestamp is None:
        return None
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise LandCoverAnalysisError(
            "Earth Engine returned invalid Dynamic World observation dates."
        )
    if not math.isfinite(timestamp):
        raise LandCoverAnalysisError(
            "Earth Engine returned invalid Dynamic World observation dates."
        )
    try:
        return datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).date()
    except (OverflowError, OSError, ValueError) as error:
        raise LandCoverAnalysisError(
            "Earth Engine returned invalid Dynamic World observation dates."
        ) from error


def _as_finite_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool):
        raise LandCoverAnalysisError(
            f"Earth Engine returned invalid Dynamic World {field_name}."
        )
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise LandCoverAnalysisError(
            f"Earth Engine returned invalid Dynamic World {field_name}."
        ) from error
    if not math.isfinite(result):
        raise LandCoverAnalysisError(
            f"Earth Engine returned invalid Dynamic World {field_name}."
        )
    return result


def _build_class_summaries(
    probability_values: Any,
    valid_area_hectares: float,
    period_name: PeriodName,
) -> list[DynamicWorldClassSummary]:
    if not isinstance(probability_values, dict):
        raise LandCoverAnalysisError(
            f"Earth Engine returned incomplete Dynamic World class probabilities "
            f"for the {period_name} period."
        )
    classes: list[DynamicWorldClassSummary] = []
    for class_id, (band_name, class_name) in enumerate(
        zip(PROBABILITY_BANDS, CLASS_NAMES, strict=True)
    ):
        probability = _as_finite_float(
            probability_values.get(band_name),
            f"{period_name} {band_name} class probability",
        )
        if not 0 <= probability <= 1:
            raise LandCoverAnalysisError(
                f"Earth Engine returned an out-of-range Dynamic World class "
                f"probability for the {period_name} period."
            )
        classes.append(
            DynamicWorldClassSummary(
                class_id=class_id,
                class_name=class_name,
                mean_probability=probability,
                probability_weighted_area_hectares=(
                    probability * valid_area_hectares
                ),
                probability_weighted_area_percent=probability * 100,
            )
        )
    return classes


def _parse_vegetation_to_built_transitions(
    statistics: Any,
) -> list[PossibleLandCoverTransition]:
    if not isinstance(statistics, dict):
        raise LandCoverAnalysisError(
            "Earth Engine returned invalid vegetation-to-built transition areas."
        )
    transitions: list[PossibleLandCoverTransition] = []
    for class_id in VEGETATION_CLASS_IDS:
        area_m2 = _as_finite_float(
            statistics.get(f"vegetation_{class_id}_to_built_m2"),
            f"class {class_id} to built transition area",
        )
        if area_m2 < 0:
            raise LandCoverAnalysisError(
                "Earth Engine returned a negative vegetation-to-built transition area."
            )
        if area_m2 > 0:
            transitions.append(
                PossibleLandCoverTransition(
                    source_class_id=class_id,
                    source_class_name=CLASS_NAMES[class_id],
                    modal_label_area_hectares=area_m2 / 10_000,
                )
            )
    return transitions


def _reduce_region(
    image: ee.Image,
    reducer: ee.Reducer,
    geometry: ee.Geometry,
) -> ee.Dictionary:
    return image.reduceRegion(
        reducer=reducer,
        geometry=geometry,
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        maxPixels=MAX_PIXELS,
    )


def _get_period(
    geometry: ee.Geometry,
    period: ObservationPeriod,
    period_name: PeriodName,
    quality: DynamicWorldQualityOptions,
) -> _PeriodResult:
    end_exclusive = period.end_date + timedelta(days=1)
    dynamic_world = (
        ee.ImageCollection(DYNAMIC_WORLD_DATASET)
        .filterBounds(geometry)
        .filterDate(period.start_date.isoformat(), end_exclusive.isoformat())
    )
    source_sentinel_2 = (
        ee.ImageCollection(SOURCE_SENTINEL_2_DATASET)
        .filterBounds(geometry)
        .filterDate(period.start_date.isoformat(), end_exclusive.isoformat())
        .filter(
            ee.Filter.lte(
                "CLOUDY_PIXEL_PERCENTAGE",
                quality.max_scene_cloud_cover_percent,
            )
        )
    )
    cloud_filtered = (
        dynamic_world.linkCollection(
            source_sentinel_2,
            linkedProperties=["CLOUDY_PIXEL_PERCENTAGE"],
        )
        .filter(
            ee.Filter.lte(
                "CLOUDY_PIXEL_PERCENTAGE",
                quality.max_scene_cloud_cover_percent,
            )
        )
    )
    metadata = ee.Dictionary(
        {
            "image_count": cloud_filtered.size(),
            "first_timestamp": cloud_filtered.aggregate_min("system:time_start"),
            "last_timestamp": cloud_filtered.aggregate_max("system:time_start"),
            "mean_source_cloud_cover": cloud_filtered.aggregate_mean(
                "CLOUDY_PIXEL_PERCENTAGE"
            ),
        }
    ).getInfo()
    if not isinstance(metadata, dict):
        raise LandCoverAnalysisError(
            f"Earth Engine returned invalid Dynamic World metadata for the "
            f"{period_name} period."
        )
    try:
        image_count_value = metadata["image_count"]
        if isinstance(image_count_value, bool):
            raise ValueError
        image_count = int(image_count_value)
    except (KeyError, TypeError, ValueError) as error:
        raise LandCoverAnalysisError(
            f"Earth Engine returned an invalid Dynamic World observation count "
            f"for the {period_name} period."
        ) from error
    if image_count < 0:
        raise LandCoverAnalysisError(
            f"Earth Engine returned an invalid Dynamic World observation count "
            f"for the {period_name} period."
        )
    if image_count == 0:
        warning = (
            f"No Dynamic World observations satisfy the area, date, and source "
            f"scene cloud filters for the {period_name} period."
        )
        return _PeriodResult(summary=None, modal_label=None, warnings=[warning])

    quality_filtered = cloud_filtered.map(
        lambda image: _mask_low_top1_probability(
            image,
            quality.minimum_top1_probability,
        )
    )
    observation_count = (
        quality_filtered.select("label")
        .count()
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        )
    )
    probability_composite = (
        quality_filtered.select(PROBABILITY_BANDS)
        .mean()
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        )
        .clip(geometry)
    )
    modal_label = (
        quality_filtered.select("label")
        .mode()
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        )
        .clip(geometry)
    )
    top_class_probability = probability_composite.reduce(ee.Reducer.max())
    top_class_probability = top_class_probability.rename("top_class_probability")

    pixel_area = ee.Image.pixelArea()
    probability_means = _reduce_region(
        probability_composite,
        ee.Reducer.mean(),
        geometry,
    )
    valid_area = _reduce_region(
        pixel_area.updateMask(probability_composite.select("water").mask())
        .rename("valid_area_m2"),
        ee.Reducer.sum(),
        geometry,
    ).get("valid_area_m2")
    total_area = _reduce_region(
        pixel_area.rename("total_area_m2"),
        ee.Reducer.sum(),
        geometry,
    ).get("total_area_m2")
    coverage_fraction = _reduce_region(
        observation_count.gt(0)
        .unmask(0, False)
        .rename("valid_coverage"),
        ee.Reducer.mean(),
        geometry,
    ).get("valid_coverage")
    mean_observation_count = _reduce_region(
        observation_count.rename("observation_count"),
        ee.Reducer.mean(),
        geometry,
    ).get("observation_count")
    mean_top_class_probability = _reduce_region(
        top_class_probability,
        ee.Reducer.mean(),
        geometry,
    ).get("top_class_probability")
    statistics = ee.Dictionary(
        {
            "probability_means": probability_means,
            "valid_area_m2": valid_area,
            "total_area_m2": total_area,
            "coverage_fraction": coverage_fraction,
            "mean_observation_count": mean_observation_count,
            "mean_top_class_probability": mean_top_class_probability,
        }
    ).getInfo()
    if not isinstance(statistics, dict):
        raise LandCoverAnalysisError(
            f"Earth Engine returned invalid Dynamic World summary statistics "
            f"for the {period_name} period."
        )

    valid_area_value = statistics.get("valid_area_m2")
    valid_area_m2 = (
        0.0
        if valid_area_value is None
        else _as_finite_float(valid_area_value, f"{period_name} valid area")
    )
    total_area_m2 = _as_finite_float(
        statistics.get("total_area_m2"),
        f"{period_name} total area",
    )
    if total_area_m2 <= 0:
        raise LandCoverAnalysisError(
            f"Earth Engine returned a non-positive AOI area for the "
            f"{period_name} period."
        )
    if valid_area_m2 <= 0:
        warning = (
            f"No Dynamic World pixels meet the configured top-1 probability "
            f"threshold for the {period_name} period."
        )
        return _PeriodResult(summary=None, modal_label=None, warnings=[warning])
    if valid_area_m2 > total_area_m2 * 1.001:
        raise LandCoverAnalysisError(
            f"Earth Engine returned an invalid Dynamic World coverage area for "
            f"the {period_name} period."
        )

    valid_area_hectares = valid_area_m2 / 10_000
    classes = _build_class_summaries(
        statistics.get("probability_means"),
        valid_area_hectares,
        period_name,
    )

    coverage_fraction_value = _as_finite_float(
        statistics.get("coverage_fraction"),
        f"{period_name} valid coverage",
    )
    mean_observations = _as_finite_float(
        statistics.get("mean_observation_count"),
        f"{period_name} contributing observation count",
    )
    mean_top_probability_value = _as_finite_float(
        statistics.get("mean_top_class_probability"),
        f"{period_name} top-class probability",
    )
    if (
        not 0 <= coverage_fraction_value <= 1
        or mean_observations < 0
        or not 0 <= mean_top_probability_value <= 1
    ):
        raise LandCoverAnalysisError(
            f"Earth Engine returned out-of-range Dynamic World statistics for "
            f"the {period_name} period."
        )

    warnings: list[str] = []
    if image_count < MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD:
        warnings.append(
            f"Only {image_count} Dynamic World observation(s) satisfy the scene "
            f"filters for the {period_name} period; the summary may be less robust."
        )
    coverage_percent = coverage_fraction_value * 100
    if coverage_percent < LOW_COVERAGE_WARNING_THRESHOLD_PERCENT:
        warnings.append(
            f"Quality-filtered Dynamic World observations cover "
            f"{coverage_percent:.1f}% of the AOI for the {period_name} period, "
            f"below the {LOW_COVERAGE_WARNING_THRESHOLD_PERCENT:.0f}% warning threshold."
        )

    cloud_cover = metadata.get("mean_source_cloud_cover")
    cloud_cover_value = (
        _as_finite_float(cloud_cover, f"{period_name} source cloud cover")
        if cloud_cover is not None
        else None
    )
    if cloud_cover_value is not None and not 0 <= cloud_cover_value <= 100:
        raise LandCoverAnalysisError(
            f"Earth Engine returned out-of-range source cloud cover for the "
            f"{period_name} period."
        )

    label_map = _create_map_layer(
        modal_label,
        visualization_min=0,
        visualization_max=8,
        palette=CLASS_PALETTE,
    )
    probability_map = _create_map_layer(
        top_class_probability,
        visualization_min=0,
        visualization_max=1,
        palette=TOP_CLASS_PROBABILITY_PALETTE,
    )
    return _PeriodResult(
        summary=DynamicWorldPeriodSummary(
            period=period_name,
            start_date=period.start_date,
            end_date=period.end_date,
            candidate_observation_count=image_count,
            first_observation_date=_timestamp_to_date(
                metadata.get("first_timestamp")
            ),
            last_observation_date=_timestamp_to_date(
                metadata.get("last_timestamp")
            ),
            mean_source_cloud_cover_percent=cloud_cover_value,
            valid_coverage_percent=coverage_percent,
            mean_contributing_observations_per_valid_pixel=mean_observations,
            mean_top_class_probability=mean_top_probability_value,
            valid_area_hectares=valid_area_hectares,
            classes=classes,
            label_map_layer=label_map,
            probability_map_layer=probability_map,
            warnings=warnings,
        ),
        modal_label=modal_label,
        warnings=warnings,
        mean_probability_image=probability_composite,
        quality_filtered_collection=quality_filtered,
    )


def _create_map_layer(
    image: ee.Image,
    *,
    visualization_min: float,
    visualization_max: float,
    palette: list[str],
) -> LandCoverMapLayer:
    map_id = image.visualize(
        min=visualization_min,
        max=visualization_max,
        palette=palette,
    ).getMapId()
    tile_fetcher = map_id.get("tile_fetcher")
    tile_url_template = getattr(tile_fetcher, "url_format", None)
    if not isinstance(tile_url_template, str) or not tile_url_template:
        raise LandCoverAnalysisError(
            "Earth Engine did not return a Dynamic World map tile URL."
        )
    return LandCoverMapLayer(
        tile_url_template=tile_url_template,
        visualization_min=visualization_min,
        visualization_max=visualization_max,
        palette=palette,
        attribution=MAP_ATTRIBUTION,
    )


def _vegetation_to_built_transitions(
    baseline_label: ee.Image,
    comparison_label: ee.Image,
    geometry: ee.Geometry,
) -> list[PossibleLandCoverTransition]:
    pixel_area = ee.Image.pixelArea()
    transition_bands: list[ee.Image] = []
    for class_id in VEGETATION_CLASS_IDS:
        band_name = f"vegetation_{class_id}_to_built_m2"
        transition_area = (
            pixel_area.updateMask(
                baseline_label.eq(class_id).And(
                    comparison_label.eq(BUILT_CLASS_ID)
                )
            )
            .unmask(0, False)
            .rename(band_name)
        )
        transition_bands.append(transition_area)

    transition_image = transition_bands[0]
    for band in transition_bands[1:]:
        transition_image = transition_image.addBands(band)
    statistics = _reduce_region(
        transition_image,
        ee.Reducer.sum(),
        geometry,
    ).getInfo()
    return _parse_vegetation_to_built_transitions(statistics)


def _period_products(period: _PeriodResult) -> DynamicWorldPeriodProducts | None:
    if period.summary is None:
        return None
    if (
        period.modal_label is None
        or period.mean_probability_image is None
        or period.quality_filtered_collection is None
    ):
        raise LandCoverAnalysisError(
            "Earth Engine returned incomplete Dynamic World analysis products."
        )
    return DynamicWorldPeriodProducts(
        summary=period.summary,
        mean_probability_image=period.mean_probability_image,
        modal_label=period.modal_label,
        quality_filtered_collection=period.quality_filtered_collection,
    )


def retrieve_dynamic_world_analysis(
    request: SatelliteRetrievalRequest,
    *,
    include_possible_vegetation_to_built_transitions: bool = True,
) -> DynamicWorldAnalysisResult:
    initialize_earth_engine()
    geometry = ee.Geometry.Polygon(
        request.area_of_interest.coordinates,
        proj="EPSG:4326",
        geodesic=False,
    )
    quality = request.dynamic_world_quality
    baseline = _get_period(
        geometry,
        request.baseline_period,
        "baseline",
        quality,
    )
    comparison = _get_period(
        geometry,
        request.comparison_period,
        "comparison",
        quality,
    )

    warnings = [*baseline.warnings, *comparison.warnings]
    transitions: list[PossibleLandCoverTransition] = []
    available = baseline.summary is not None and comparison.summary is not None
    if available and include_possible_vegetation_to_built_transitions:
        if baseline.modal_label is None or comparison.modal_label is None:
            raise LandCoverAnalysisError(
                "Earth Engine returned incomplete Dynamic World period results."
            )
        transitions = _vegetation_to_built_transitions(
            baseline.modal_label,
            comparison.modal_label,
            geometry,
        )
        if not transitions:
            warnings.append(
                "No vegetation-to-built modal-label transitions were identified "
                "in the quality-filtered observations."
            )
    elif not available:
        warnings.append(
            "A two-period Dynamic World comparison is unavailable because at "
            "least one period has insufficient usable observations."
        )

    response = DynamicWorldComparisonResponse(
        dataset=DYNAMIC_WORLD_DATASET,
        output_crs=OUTPUT_CRS,
        output_resolution_m=DYNAMIC_WORLD_RESOLUTION_METERS,
        available=available,
        probability_bands=PROBABILITY_BANDS,
        max_scene_cloud_cover_percent=quality.max_scene_cloud_cover_percent,
        minimum_top1_probability=quality.minimum_top1_probability,
        minimum_image_count_warning_threshold=(
            MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD
        ),
        low_coverage_warning_threshold_percent=(
            LOW_COVERAGE_WARNING_THRESHOLD_PERCENT
        ),
        probability_interpretation_note=PROBABILITY_INTERPRETATION_NOTE,
        transition_interpretation_note=TRANSITION_INTERPRETATION_NOTE,
        baseline=baseline.summary,
        comparison=comparison.summary,
        possible_vegetation_to_built_transitions=transitions,
        warnings=warnings,
    )
    return DynamicWorldAnalysisResult(
        response=response,
        baseline=_period_products(baseline),
        comparison=_period_products(comparison),
    )


def retrieve_dynamic_world_comparison(
    request: SatelliteRetrievalRequest,
) -> DynamicWorldComparisonResponse:
    return retrieve_dynamic_world_analysis(request).response
