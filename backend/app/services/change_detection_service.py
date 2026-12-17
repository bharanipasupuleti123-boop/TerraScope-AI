import math
from datetime import date
from typing import Any, Literal

import ee

from app.schemas.analysis import SatelliteRetrievalRequest
from app.schemas.change_detection import (
    AreaMeasurement,
    ChangeDetectionParameters,
    ChangeEvidenceFactor,
    ChangeMapLayer,
    ChangePeriodQuality,
    EnvironmentalChangeResponse,
    EvidenceAssessment,
    ImportantTransition,
    TransitionArea,
    TransitionMatrix,
    TransitionMatrixRow,
    UrbanChangeSummary,
    VegetationChangeSummary,
)
from app.schemas.indices import PeriodName
from app.schemas.satellite import ObservationMetadata
from app.services.analysis_service import calculate_ndbi, calculate_ndvi
from app.services.land_cover_service import (
    BUILT_CLASS_ID,
    CLASS_NAMES,
    DYNAMIC_WORLD_DATASET,
    DynamicWorldAnalysisResult,
    VEGETATION_CLASS_IDS,
)
from app.services.satellite_grid import (
    DYNAMIC_WORLD_RESOLUTION_METERS,
    MAX_PIXELS,
    OUTPUT_CRS,
    OUTPUT_RESOLUTION_METERS,
)

VEGETATION_BANDS = [
    "trees",
    "grass",
    "flooded_vegetation",
    "crops",
    "shrub_and_scrub",
]
TRANSITION_CLASS_IDS = tuple(range(9))
VEGETATION_OR_BARE_CLASS_IDS = (*VEGETATION_CLASS_IDS, 7)
CHANGE_DATA_SOURCES = [
    "COPERNICUS/S2_SR_HARMONIZED",
    DYNAMIC_WORLD_DATASET,
]
MAP_ATTRIBUTION = (
    "Sentinel-2 © Copernicus; Dynamic World © Google, National Geographic "
    "Society, and World Resources Institute; map tiles © Google Earth Engine"
)
INTERPRETATION_NOTE = (
    "Change labels and evidence strength use the returned, configurable "
    "screening rules. Evidence strength is an ordinal checklist, not a "
    "calibrated probability. Observed index and model-output changes do not "
    "establish deforestation, construction intent, or environmental cause."
)
NDVI_CHANGE_PALETTE = [
    "#a50026",
    "#f46d43",
    "#ffffbf",
    "#a6d96a",
    "#006837",
]
VEGETATION_DECLINE_PALETTE = ["#fee08b", "#f46d43", "#a50026"]
NDBI_CHANGE_PALETTE = ["#2166ac", "#f7f7f7", "#b2182b"]
BUILT_CHANGE_PALETTE = ["#fff7ec", "#fdbb84", "#e34a33", "#7f0000"]


class ChangeDetectionError(Exception):
    """Raised when Earth Engine returns invalid change-detection results."""


def _finite_number(value: Any, description: str) -> float:
    if isinstance(value, bool):
        raise ChangeDetectionError(f"Earth Engine returned invalid {description}.")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ChangeDetectionError(
            f"Earth Engine returned invalid {description}."
        ) from error
    if not math.isfinite(number):
        raise ChangeDetectionError(f"Earth Engine returned invalid {description}.")
    return number


def _area_measurement(area_m2: float) -> AreaMeasurement:
    if area_m2 < 0:
        raise ChangeDetectionError("Earth Engine returned a negative change area.")
    return AreaMeasurement(
        hectares=area_m2 / 10_000,
        square_kilometres=area_m2 / 1_000_000,
    )


def _on_change_grid(image: ee.Image, geometry: ee.Geometry) -> ee.Image:
    return _on_change_grid_with_reducer(
        image,
        geometry,
        ee.Reducer.mean(),
    )


def _on_change_grid_with_reducer(
    image: ee.Image,
    geometry: ee.Geometry,
    reducer: ee.Reducer,
) -> ee.Image:
    return (
        image.reduceResolution(
            reducer=reducer,
            maxPixels=16,
        )
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=OUTPUT_RESOLUTION_METERS,
        )
        .clip(geometry)
    )


def _sum_probability_bands(
    image: ee.Image,
    bands: list[str],
    output_name: str,
) -> ee.Image:
    return image.select(bands).reduce(ee.Reducer.sum()).rename(output_name)


def _vegetation_support_for_observation(
    image: ee.Image,
    baseline_vegetation_probability: ee.Image,
    baseline_tree_probability: ee.Image,
    threshold: float,
) -> ee.Image:
    observation_vegetation_probability = _sum_probability_bands(
        image,
        VEGETATION_BANDS,
        "vegetation_probability",
    ).setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    baseline_vegetation_probability = baseline_vegetation_probability.setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    baseline_tree_probability = baseline_tree_probability.setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    observation_tree_probability = image.select("trees").setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    vegetation_decline = observation_vegetation_probability.lte(
        baseline_vegetation_probability.subtract(threshold)
    )
    tree_decline = observation_tree_probability.lte(
        baseline_tree_probability.subtract(threshold)
    )
    return vegetation_decline.Or(tree_decline).rename("vegetation_decline_support")


def _built_support_for_observation(
    image: ee.Image,
    baseline_built_probability: ee.Image,
    threshold: float,
) -> ee.Image:
    observation_built_probability = image.select("built").setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    baseline_built_probability = baseline_built_probability.setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    return (
        observation_built_probability
        .gte(baseline_built_probability.add(threshold))
        .rename("built_expansion_support")
    )


def _persistence_condition(
    observations: ee.ImageCollection,
    support_function: Any,
    parameters: ChangeDetectionParameters,
) -> tuple[ee.Image, ee.Image]:
    observation_count = (
        observations.select("label")
        .count()
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        )
    )
    support_count = (
        observations.map(support_function)
        .sum()
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=DYNAMIC_WORLD_RESOLUTION_METERS,
        )
    )
    support_fraction = support_count.divide(observation_count)
    persistent = observation_count.gte(
        parameters.minimum_persistent_observations
    ).And(
        support_fraction.gte(parameters.minimum_persistence_fraction)
    )
    persistent_on_change_grid = (
        persistent.reduceResolution(
            reducer=ee.Reducer.mean(),
            maxPixels=16,
        )
        .setDefaultProjection(
            crs=OUTPUT_CRS,
            scale=OUTPUT_RESOLUTION_METERS,
        )
        .gte(0.5)
    )
    return persistent_on_change_grid, support_fraction


def _reduce_region(
    image: ee.Image,
    reducer: ee.Reducer,
    geometry: ee.Geometry,
) -> dict[str, Any]:
    result = image.reduceRegion(
        reducer=reducer,
        geometry=geometry,
        crs=OUTPUT_CRS,
        scale=OUTPUT_RESOLUTION_METERS,
        maxPixels=MAX_PIXELS,
    ).getInfo()
    if not isinstance(result, dict):
        raise ChangeDetectionError("Earth Engine returned invalid change statistics.")
    return result


def _add_masked_area_band(
    image: ee.Image | None,
    band_name: str,
    pixel_area: ee.Image,
) -> ee.Image:
    if image is None:
        raise ChangeDetectionError("Change-analysis masks are incomplete.")
    return (
        pixel_area.updateMask(image)
        .unmask(0, False)
        .rename(band_name)
    )


def _area_statistics(
    masks: dict[str, ee.Image],
    geometry: ee.Geometry,
) -> dict[str, float]:
    pixel_area = ee.Image.pixelArea()
    bands = [
        _add_masked_area_band(mask, name, pixel_area)
        for name, mask in masks.items()
    ]
    area_image = bands[0]
    for band in bands[1:]:
        area_image = area_image.addBands(band)
    values = _reduce_region(area_image, ee.Reducer.sum(), geometry)
    return {
        name: _finite_number(values.get(name), f"{name} area")
        for name in masks
    }


def _transition_matrix(
    baseline_label: ee.Image,
    comparison_label: ee.Image,
    geometry: ee.Geometry,
) -> tuple[TransitionMatrix | None, list[ImportantTransition], float | None]:
    baseline = _on_change_grid_with_reducer(
        baseline_label,
        geometry,
        ee.Reducer.mode(),
    )
    comparison = _on_change_grid_with_reducer(
        comparison_label,
        geometry,
        ee.Reducer.mode(),
    )
    pixel_area = ee.Image.pixelArea()
    bands: list[ee.Image] = []
    for source_id in TRANSITION_CLASS_IDS:
        for target_id in TRANSITION_CLASS_IDS:
            mask = baseline.eq(source_id).And(comparison.eq(target_id))
            bands.append(
                _add_masked_area_band(
                    mask,
                    f"transition_{source_id}_{target_id}_m2",
                    pixel_area,
                )
            )
    paired_valid_mask = baseline.mask().And(comparison.mask())
    paired_area_band = _add_masked_area_band(
        paired_valid_mask,
        "paired_valid_area_m2",
        pixel_area,
    )
    matrix_image = bands[0]
    for band in (*bands[1:], paired_area_band):
        matrix_image = matrix_image.addBands(band)
    statistics = _reduce_region(matrix_image, ee.Reducer.sum(), geometry)
    paired_area_m2 = _finite_number(
        statistics.get("paired_valid_area_m2"),
        "paired valid area",
    )
    if paired_area_m2 <= 0:
        return None, [], None

    rows: list[TransitionMatrixRow] = []
    nonzero_transitions: list[tuple[float, ImportantTransition]] = []
    total_conversion_area_m2 = 0.0
    vegetation_or_bare_to_built_area_m2 = 0.0
    for source_id in TRANSITION_CLASS_IDS:
        cells: list[TransitionArea] = []
        for target_id in TRANSITION_CLASS_IDS:
            area_m2 = _finite_number(
                statistics.get(f"transition_{source_id}_{target_id}_m2"),
                f"class {source_id} to class {target_id} transition area",
            )
            area = _area_measurement(area_m2)
            cells.append(
                TransitionArea(
                    target_class_id=target_id,
                    target_class_name=CLASS_NAMES[target_id],
                    area=area,
                )
            )
            if source_id != target_id:
                total_conversion_area_m2 += area_m2
            if source_id in VEGETATION_OR_BARE_CLASS_IDS and target_id == BUILT_CLASS_ID:
                vegetation_or_bare_to_built_area_m2 += area_m2
            if area_m2 > 0 and source_id != target_id:
                nonzero_transitions.append(
                    (
                        area_m2,
                        ImportantTransition(
                            source_class_id=source_id,
                            source_class_name=CLASS_NAMES[source_id],
                            target_class_id=target_id,
                            target_class_name=CLASS_NAMES[target_id],
                            area=area,
                        ),
                    )
                )
        rows.append(
            TransitionMatrixRow(
                source_class_id=source_id,
                source_class_name=CLASS_NAMES[source_id],
                transitions=cells,
            )
        )

    nonzero_transitions.sort(key=lambda item: item[0], reverse=True)
    matrix = TransitionMatrix(
        source_dataset=DYNAMIC_WORLD_DATASET,
        area_basis=(
            "Intersection of period modal labels, measured with Earth Engine "
            f"pixelArea on the equal-area {OUTPUT_CRS} 20 m grid."
        ),
        paired_valid_area=_area_measurement(paired_area_m2),
        rows=rows,
    )
    return (
        matrix,
        [transition for _, transition in nonzero_transitions[:5]],
        total_conversion_area_m2,
    )


def _create_map_layer(
    image: ee.Image,
    geometry: ee.Geometry,
    *,
    visualization_min: float,
    visualization_max: float,
    palette: list[str],
) -> ChangeMapLayer:
    map_id = (
        _on_change_grid(image, geometry)
        .visualize(
            min=visualization_min,
            max=visualization_max,
            palette=palette,
        )
        .getMapId()
    )
    tile_fetcher = map_id.get("tile_fetcher")
    tile_url_template = getattr(tile_fetcher, "url_format", None)
    if not isinstance(tile_url_template, str) or not tile_url_template:
        raise ChangeDetectionError(
            "Earth Engine did not return a change-detection map tile URL."
        )
    return ChangeMapLayer(
        tile_url_template=tile_url_template,
        visualization_min=visualization_min,
        visualization_max=visualization_max,
        palette=palette,
        attribution=MAP_ATTRIBUTION,
    )


def _period_quality(
    period_name: PeriodName,
    period_start: date,
    period_end: date,
    sentinel_metadata: ObservationMetadata,
    dynamic_world_period: Any,
) -> ChangePeriodQuality:
    return ChangePeriodQuality(
        period=period_name,
        start_date=period_start,
        end_date=period_end,
        sentinel2_observation_count=sentinel_metadata.available_image_count,
        sentinel2_first_observation_date=sentinel_metadata.first_observation_date,
        sentinel2_last_observation_date=sentinel_metadata.last_observation_date,
        sentinel2_mean_scene_cloud_cover_percent=(
            sentinel_metadata.mean_scene_cloud_cover_percent
        ),
        sentinel2_valid_coverage_percent=sentinel_metadata.valid_coverage_percent,
        sentinel2_mean_valid_observations_per_pixel=(
            sentinel_metadata.mean_valid_observations_per_pixel
        ),
        dynamic_world_observation_count=(
            dynamic_world_period.candidate_observation_count
            if dynamic_world_period is not None
            else None
        ),
        dynamic_world_first_observation_date=(
            dynamic_world_period.first_observation_date
            if dynamic_world_period is not None
            else None
        ),
        dynamic_world_last_observation_date=(
            dynamic_world_period.last_observation_date
            if dynamic_world_period is not None
            else None
        ),
        dynamic_world_mean_scene_cloud_cover_percent=(
            dynamic_world_period.mean_source_cloud_cover_percent
            if dynamic_world_period is not None
            else None
        ),
        dynamic_world_valid_coverage_percent=(
            dynamic_world_period.valid_coverage_percent
            if dynamic_world_period is not None
            else None
        ),
        dynamic_world_mean_contributing_observations_per_valid_pixel=(
            dynamic_world_period.mean_contributing_observations_per_valid_pixel
            if dynamic_world_period is not None
            else None
        ),
    )


def _data_availability(
    baseline_quality: ChangePeriodQuality,
    comparison_quality: ChangePeriodQuality,
    parameters: ChangeDetectionParameters,
) -> bool:
    return all(
        (
            quality.sentinel2_observation_count
            >= parameters.minimum_persistent_observations,
            quality.dynamic_world_observation_count
            is not None
            and quality.dynamic_world_observation_count
            >= parameters.minimum_persistent_observations,
            quality.dynamic_world_valid_coverage_percent is not None
            and quality.dynamic_world_valid_coverage_percent > 0,
            quality.sentinel2_valid_coverage_percent > 0,
        )
        for quality in (baseline_quality, comparison_quality)
    )


def _observation_quality(
    baseline_quality: ChangePeriodQuality,
    comparison_quality: ChangePeriodQuality,
    minimum_coverage_percent: float,
    maximum_scene_cloud_cover_percent: float,
) -> bool:
    for quality in (baseline_quality, comparison_quality):
        coverages = (
            quality.sentinel2_valid_coverage_percent,
            quality.dynamic_world_valid_coverage_percent,
        )
        clouds = (
            quality.sentinel2_mean_scene_cloud_cover_percent,
            quality.dynamic_world_mean_scene_cloud_cover_percent,
        )
        if any(value is None or value < minimum_coverage_percent for value in coverages):
            return False
        if any(
            value is None or value > maximum_scene_cloud_cover_percent
            for value in clouds
        ):
            return False
    return True


def _evidence_assessment(
    *,
    data_available: bool,
    observation_quality: bool,
    persistent_change: bool,
    indicators_agree: bool,
    seasonal_windows_match: bool,
    has_candidate_change: bool,
    parameters: ChangeDetectionParameters,
) -> EvidenceAssessment:
    factors = [
        ChangeEvidenceFactor(
            criterion="data_availability",
            met=data_available,
            explanation=(
                f"Both sources have at least "
                f"{parameters.minimum_persistent_observations} usable images in "
                "each period."
            ),
        ),
        ChangeEvidenceFactor(
            criterion="observation_quality",
            met=observation_quality,
            explanation=(
                f"All period/source coverages meet "
                f"{parameters.minimum_valid_coverage_percent:.0f}% and mean scene "
                "cloud cover meets the configured cloud ceiling."
            ),
        ),
        ChangeEvidenceFactor(
            criterion="temporal_persistence",
            met=persistent_change,
            explanation=(
                f"Change support reaches the configured "
                f"{parameters.minimum_persistence_fraction:.0%} fraction in at "
                f"least {parameters.minimum_persistent_observations} comparison "
                "observations."
            ),
        ),
        ChangeEvidenceFactor(
            criterion="indicator_agreement",
            met=indicators_agree,
            explanation=(
                "The index-change and Dynamic World probability-change "
                "indicators agree over a non-zero measured area."
            ),
        ),
        ChangeEvidenceFactor(
            criterion="seasonal_comparability",
            met=seasonal_windows_match,
            explanation=(
                "The two periods use matching calendar-season windows."
                if seasonal_windows_match
                else "The selected periods use different calendar-season windows."
            ),
        ),
    ]
    met_count = sum(factor.met for factor in factors)
    if not data_available or not has_candidate_change:
        strength: Literal["insufficient evidence", "limited", "moderate", "strong"] = (
            "insufficient evidence"
        )
    elif met_count >= 4:
        strength = "strong"
    elif met_count >= 2:
        strength = "moderate"
    else:
        strength = "limited"
    return EvidenceAssessment(
        strength=strength,
        factors=factors,
        interpretation=(
            f"Ordinal checklist: {met_count} of {len(factors)} criteria met. "
            "This is not a statistical probability or calibrated confidence score."
        ),
    )


def _empty_response(
    request: SatelliteRetrievalRequest,
    baseline_metadata: ObservationMetadata,
    comparison_metadata: ObservationMetadata,
    dynamic_world: DynamicWorldAnalysisResult,
    seasonal_windows_match: bool,
    reason: str,
) -> EnvironmentalChangeResponse:
    parameters = request.change_detection
    baseline_period = dynamic_world.baseline.summary if dynamic_world.baseline else None
    comparison_period = (
        dynamic_world.comparison.summary if dynamic_world.comparison else None
    )
    baseline_quality = _period_quality(
        "baseline",
        request.baseline_period.start_date,
        request.baseline_period.end_date,
        baseline_metadata,
        baseline_period,
    )
    comparison_quality = _period_quality(
        "comparison",
        request.comparison_period.start_date,
        request.comparison_period.end_date,
        comparison_metadata,
        comparison_period,
    )
    availability = _data_availability(
        baseline_quality,
        comparison_quality,
        parameters,
    )
    quality = _observation_quality(
        baseline_quality,
        comparison_quality,
        parameters.minimum_valid_coverage_percent,
        request.dynamic_world_quality.max_scene_cloud_cover_percent,
    )
    no_evidence = _evidence_assessment(
        data_available=availability,
        observation_quality=quality,
        persistent_change=False,
        indicators_agree=False,
        seasonal_windows_match=seasonal_windows_match,
        has_candidate_change=False,
        parameters=parameters,
    )
    warnings = [
        reason,
        *baseline_metadata.warnings,
        *comparison_metadata.warnings,
        *dynamic_world.response.warnings,
    ]
    if not seasonal_windows_match:
        warnings.append(
            "The observation periods use different calendar-season windows; "
            "seasonal effects may contribute to measured differences."
        )
    return EnvironmentalChangeResponse(
        status="insufficient evidence",
        data_sources=CHANGE_DATA_SOURCES,
        output_crs=OUTPUT_CRS,
        output_resolution_m=OUTPUT_RESOLUTION_METERS,
        seasonal_windows_match=seasonal_windows_match,
        parameters=parameters,
        baseline_quality=baseline_quality,
        comparison_quality=comparison_quality,
        vegetation=VegetationChangeSummary(
            interpretation="insufficient evidence",
            mean_ndvi_change=None,
            mean_tree_probability_change=None,
            mean_vegetation_probability_change=None,
            possible_decline_area=None,
            persistent_loss_area=None,
            persistent_share_of_decline_area_percent=None,
            ndvi_change_map=None,
            possible_decline_map=None,
            persistent_loss_map=None,
            evidence=no_evidence,
            warnings=[reason],
        ),
        urban=UrbanChangeSummary(
            interpretation="insufficient evidence",
            mean_ndbi_change=None,
            mean_built_probability_change=None,
            potential_expansion_area=None,
            persistent_expansion_area=None,
            persistent_share_of_expansion_area_percent=None,
            ndbi_change_map=None,
            built_probability_change_map=None,
            expansion_map=None,
            evidence=no_evidence,
            warnings=[reason],
        ),
        transition_matrix=None,
        land_cover_conversion_interpretation="insufficient evidence",
        land_cover_conversion_area=None,
        possible_vegetation_or_bare_to_built_area=None,
        important_transitions=[],
        interpretation_note=INTERPRETATION_NOTE,
        warnings=warnings,
    )


def analyze_environmental_change(
    request: SatelliteRetrievalRequest,
    geometry: ee.Geometry,
    baseline_sentinel_composite: ee.Image,
    comparison_sentinel_composite: ee.Image,
    baseline_sentinel_metadata: ObservationMetadata,
    comparison_sentinel_metadata: ObservationMetadata,
    dynamic_world: DynamicWorldAnalysisResult,
    seasonal_windows_match: bool,
) -> EnvironmentalChangeResponse:
    parameters = request.change_detection
    baseline = dynamic_world.baseline
    comparison = dynamic_world.comparison
    if baseline is None or comparison is None:
        return _empty_response(
            request,
            baseline_sentinel_metadata,
            comparison_sentinel_metadata,
            dynamic_world,
            seasonal_windows_match,
            "Dynamic World is unavailable for at least one period; integrated "
            "change indicators cannot be compared.",
        )

    baseline_ndvi = _on_change_grid(calculate_ndvi(baseline_sentinel_composite), geometry)
    comparison_ndvi = _on_change_grid(
        calculate_ndvi(comparison_sentinel_composite),
        geometry,
    )
    baseline_ndbi = _on_change_grid(calculate_ndbi(baseline_sentinel_composite), geometry)
    comparison_ndbi = _on_change_grid(
        calculate_ndbi(comparison_sentinel_composite),
        geometry,
    )
    baseline_probabilities = _on_change_grid(
        baseline.mean_probability_image,
        geometry,
    )
    comparison_probabilities = _on_change_grid(
        comparison.mean_probability_image,
        geometry,
    )

    ndvi_change = comparison_ndvi.subtract(baseline_ndvi).rename("ndvi_change")
    ndbi_change = comparison_ndbi.subtract(baseline_ndbi).rename("ndbi_change")
    tree_probability_change = (
        comparison_probabilities.select("trees")
        .subtract(baseline_probabilities.select("trees"))
        .rename("tree_probability_change")
    )
    baseline_vegetation_probability = _sum_probability_bands(
        baseline_probabilities,
        VEGETATION_BANDS,
        "vegetation_probability",
    )
    comparison_vegetation_probability = _sum_probability_bands(
        comparison_probabilities,
        VEGETATION_BANDS,
        "vegetation_probability",
    )
    vegetation_probability_change = comparison_vegetation_probability.subtract(
        baseline_vegetation_probability
    ).rename("vegetation_probability_change")
    baseline_built_probability = baseline_probabilities.select("built")
    comparison_built_probability = comparison_probabilities.select("built")
    built_probability_change = comparison_built_probability.subtract(
        baseline_built_probability
    ).rename("built_probability_change")
    baseline_vegetation_reference = _sum_probability_bands(
        baseline.mean_probability_image,
        VEGETATION_BANDS,
        "vegetation_probability",
    ).setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    baseline_tree_reference = baseline.mean_probability_image.select(
        "trees"
    ).setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )
    baseline_built_reference = baseline.mean_probability_image.select(
        "built"
    ).setDefaultProjection(
        crs=OUTPUT_CRS,
        scale=DYNAMIC_WORLD_RESOLUTION_METERS,
    )

    ndvi_decline = ndvi_change.lte(-parameters.ndvi_decline_threshold)
    vegetation_probability_decline = vegetation_probability_change.lte(
        -parameters.vegetation_probability_decline_threshold
    )
    tree_probability_decline = tree_probability_change.lte(
        -parameters.vegetation_probability_decline_threshold
    )
    dynamic_world_decline = vegetation_probability_decline.Or(
        tree_probability_decline
    )
    possible_vegetation_decline = ndvi_decline.Or(dynamic_world_decline)
    vegetation_indicator_agreement = ndvi_decline.And(dynamic_world_decline)

    vegetation_persistent, _ = _persistence_condition(
        comparison.quality_filtered_collection,
        lambda image: _vegetation_support_for_observation(
            image,
            baseline_vegetation_reference,
            baseline_tree_reference,
            parameters.vegetation_probability_decline_threshold,
        ),
        parameters,
    )
    persistent_vegetation_loss = vegetation_indicator_agreement.And(
        vegetation_persistent
    )

    ndbi_increase = ndbi_change.gte(parameters.ndbi_increase_threshold)
    built_probability_increase = built_probability_change.gte(
        parameters.built_probability_increase_threshold
    )
    potential_urban_expansion = ndbi_increase.And(built_probability_increase)
    urban_persistent, _ = _persistence_condition(
        comparison.quality_filtered_collection,
        lambda image: _built_support_for_observation(
            image,
            baseline_built_reference,
            parameters.built_probability_increase_threshold,
        ),
        parameters,
    )
    persistent_urban_expansion = potential_urban_expansion.And(urban_persistent)
    vegetation_common_valid = ndvi_change.mask().And(
        vegetation_probability_change.mask()
    )
    urban_common_valid = ndbi_change.mask().And(
        built_probability_change.mask()
    )

    delta_image = (
        ndvi_change.addBands(tree_probability_change)
        .addBands(vegetation_probability_change)
        .addBands(ndbi_change)
        .addBands(built_probability_change)
    )
    delta_statistics = _reduce_region(
        delta_image,
        ee.Reducer.mean(),
        geometry,
    )
    areas = _area_statistics(
        {
            "vegetation_common_valid_m2": vegetation_common_valid,
            "urban_common_valid_m2": urban_common_valid,
            "possible_vegetation_decline_m2": possible_vegetation_decline,
            "vegetation_indicator_agreement_m2": vegetation_indicator_agreement,
            "persistent_vegetation_loss_m2": persistent_vegetation_loss,
            "potential_urban_expansion_m2": potential_urban_expansion,
            "persistent_urban_expansion_m2": persistent_urban_expansion,
        },
        geometry,
    )
    matrix, important_transitions, conversion_area_m2 = _transition_matrix(
        baseline.modal_label,
        comparison.modal_label,
        geometry,
    )

    mean_ndvi_change = delta_statistics.get("ndvi_change_mean")
    mean_tree_change = delta_statistics.get("tree_probability_change_mean")
    mean_vegetation_change = delta_statistics.get(
        "vegetation_probability_change_mean"
    )
    mean_ndbi_change = delta_statistics.get("ndbi_change_mean")
    mean_built_change = delta_statistics.get("built_probability_change_mean")
    means = {
        "mean NDVI change": mean_ndvi_change,
        "mean tree probability change": mean_tree_change,
        "mean vegetation probability change": mean_vegetation_change,
        "mean NDBI change": mean_ndbi_change,
        "mean built probability change": mean_built_change,
    }
    parsed_means = {
        name: _finite_number(value, name) if value is not None else None
        for name, value in means.items()
    }

    possible_area_m2 = areas["possible_vegetation_decline_m2"]
    agreement_area_m2 = areas["vegetation_indicator_agreement_m2"]
    persistent_area_m2 = areas["persistent_vegetation_loss_m2"]
    urban_area_m2 = areas["potential_urban_expansion_m2"]
    persistent_urban_area_m2 = areas["persistent_urban_expansion_m2"]
    baseline_quality = _period_quality(
        "baseline",
        request.baseline_period.start_date,
        request.baseline_period.end_date,
        baseline_sentinel_metadata,
        baseline.summary,
    )
    comparison_quality = _period_quality(
        "comparison",
        request.comparison_period.start_date,
        request.comparison_period.end_date,
        comparison_sentinel_metadata,
        comparison.summary,
    )
    data_available = _data_availability(
        baseline_quality,
        comparison_quality,
        parameters,
    )
    vegetation_data_available = (
        data_available and areas["vegetation_common_valid_m2"] > 0
    )
    urban_data_available = data_available and areas["urban_common_valid_m2"] > 0
    quality_met = _observation_quality(
        baseline_quality,
        comparison_quality,
        parameters.minimum_valid_coverage_percent,
        request.dynamic_world_quality.max_scene_cloud_cover_percent,
    )
    vegetation_evidence = _evidence_assessment(
        data_available=vegetation_data_available,
        observation_quality=quality_met,
        persistent_change=vegetation_data_available and persistent_area_m2 > 0,
        indicators_agree=vegetation_data_available and agreement_area_m2 > 0,
        seasonal_windows_match=seasonal_windows_match,
        has_candidate_change=(
            vegetation_data_available and possible_area_m2 > 0
        ),
        parameters=parameters,
    )
    urban_evidence = _evidence_assessment(
        data_available=urban_data_available,
        observation_quality=quality_met,
        persistent_change=urban_data_available and persistent_urban_area_m2 > 0,
        indicators_agree=urban_data_available and urban_area_m2 > 0,
        seasonal_windows_match=seasonal_windows_match,
        has_candidate_change=urban_data_available and urban_area_m2 > 0,
        parameters=parameters,
    )

    vegetation_interpretation: Literal[
        "possible vegetation decline",
        "possible persistent vegetation loss",
        "insufficient evidence",
    ] = (
        "possible persistent vegetation loss"
        if vegetation_data_available and persistent_area_m2 > 0
        else "possible vegetation decline"
        if vegetation_data_available and possible_area_m2 > 0
        else "insufficient evidence"
    )
    urban_interpretation: Literal[
        "potential built-up expansion",
        "insufficient evidence",
    ] = (
        "potential built-up expansion"
        if urban_data_available and urban_area_m2 > 0
        else "insufficient evidence"
    )

    vegetation_warnings: list[str] = []
    urban_warnings: list[str] = []
    if not vegetation_data_available:
        vegetation_warnings.append(
            "Insufficient overlapping valid NDVI and Dynamic World vegetation "
            "pixels are available for this comparison."
        )
    elif possible_area_m2 == 0:
        vegetation_warnings.append(
            "No pixels met the configured vegetation-change screening criteria; "
            "this does not establish that no change occurred."
        )
    elif persistent_area_m2 == 0:
        vegetation_warnings.append(
            "No vegetation-change pixels met the configured temporal-persistence "
            "criterion."
        )
    if not urban_data_available:
        urban_warnings.append(
            "Insufficient overlapping valid NDBI and Dynamic World built "
            "probability pixels are available for this comparison."
        )
    elif urban_area_m2 == 0:
        urban_warnings.append(
            "No pixels met both the configured NDBI-increase and built-probability "
            "increase criteria."
        )
    elif persistent_urban_area_m2 == 0:
        urban_warnings.append(
            "No candidate built-up expansion pixels met the configured "
            "temporal-persistence criterion."
        )

    ndvi_map = _create_map_layer(
        ndvi_change,
        geometry,
        visualization_min=-0.5,
        visualization_max=0.5,
        palette=NDVI_CHANGE_PALETTE,
    )
    decline_map = _create_map_layer(
        ndvi_change.updateMask(possible_vegetation_decline),
        geometry,
        visualization_min=-0.5,
        visualization_max=0,
        palette=VEGETATION_DECLINE_PALETTE,
    )
    persistent_loss_map = _create_map_layer(
        ndvi_change.updateMask(persistent_vegetation_loss),
        geometry,
        visualization_min=-0.5,
        visualization_max=0,
        palette=VEGETATION_DECLINE_PALETTE,
    )
    ndbi_map = _create_map_layer(
        ndbi_change,
        geometry,
        visualization_min=-0.5,
        visualization_max=0.5,
        palette=NDBI_CHANGE_PALETTE,
    )
    built_probability_map = _create_map_layer(
        built_probability_change,
        geometry,
        visualization_min=-0.5,
        visualization_max=0.5,
        palette=BUILT_CHANGE_PALETTE,
    )
    expansion_map = _create_map_layer(
        built_probability_change.updateMask(potential_urban_expansion),
        geometry,
        visualization_min=0,
        visualization_max=0.5,
        palette=BUILT_CHANGE_PALETTE,
    )

    warnings = [
        *baseline_sentinel_metadata.warnings,
        *comparison_sentinel_metadata.warnings,
        *dynamic_world.response.warnings,
    ]
    if not seasonal_windows_match:
        warnings.append(
            "The observation periods use different calendar-season windows; "
            "seasonal effects may contribute to measured differences."
        )
    if matrix is None:
        warnings.append(
            "The periods have no overlapping valid Dynamic World pixels; "
            "a transition matrix cannot be produced."
        )
    if not data_available:
        warnings.append(
            "One or more sources have fewer than the configured minimum number "
            "of observations or insufficient valid coverage for strong evidence."
        )
    if not quality_met:
        warnings.append(
            "One or more sources do not meet the configured valid-coverage or "
            "mean-cloud quality criteria."
        )
    if not vegetation_data_available:
        warnings.append(
            "Vegetation change metrics do not have sufficient common valid pixel "
            "coverage for a supported interpretation."
        )
    if not urban_data_available:
        warnings.append(
            "Urban change metrics do not have sufficient common valid pixel "
            "coverage for a supported interpretation."
        )
    analysis_available = (
        vegetation_data_available or urban_data_available or matrix is not None
    )

    return EnvironmentalChangeResponse(
        status="available" if analysis_available else "insufficient evidence",
        data_sources=CHANGE_DATA_SOURCES,
        output_crs=OUTPUT_CRS,
        output_resolution_m=OUTPUT_RESOLUTION_METERS,
        seasonal_windows_match=seasonal_windows_match,
        parameters=parameters,
        baseline_quality=baseline_quality,
        comparison_quality=comparison_quality,
        vegetation=VegetationChangeSummary(
            interpretation=vegetation_interpretation,
            mean_ndvi_change=(
                parsed_means["mean NDVI change"]
                if vegetation_data_available
                else None
            ),
            mean_tree_probability_change=(
                parsed_means["mean tree probability change"]
                if vegetation_data_available
                else None
            ),
            mean_vegetation_probability_change=(
                parsed_means["mean vegetation probability change"]
                if vegetation_data_available
                else None
            ),
            possible_decline_area=(
                _area_measurement(possible_area_m2)
                if vegetation_data_available
                else None
            ),
            persistent_loss_area=(
                _area_measurement(persistent_area_m2)
                if vegetation_data_available
                else None
            ),
            persistent_share_of_decline_area_percent=(
                persistent_area_m2 / possible_area_m2 * 100
                if vegetation_data_available and possible_area_m2 > 0
                else None
            ),
            ndvi_change_map=ndvi_map,
            possible_decline_map=(
                decline_map if vegetation_data_available else None
            ),
            persistent_loss_map=(
                persistent_loss_map if vegetation_data_available else None
            ),
            evidence=vegetation_evidence,
            warnings=vegetation_warnings,
        ),
        urban=UrbanChangeSummary(
            interpretation=urban_interpretation,
            mean_ndbi_change=(
                parsed_means["mean NDBI change"] if urban_data_available else None
            ),
            mean_built_probability_change=(
                parsed_means["mean built probability change"]
                if urban_data_available
                else None
            ),
            potential_expansion_area=(
                _area_measurement(urban_area_m2)
                if urban_data_available
                else None
            ),
            persistent_expansion_area=(
                _area_measurement(persistent_urban_area_m2)
                if urban_data_available
                else None
            ),
            persistent_share_of_expansion_area_percent=(
                persistent_urban_area_m2 / urban_area_m2 * 100
                if urban_data_available and urban_area_m2 > 0
                else None
            ),
            ndbi_change_map=ndbi_map,
            built_probability_change_map=built_probability_map,
            expansion_map=expansion_map if urban_data_available else None,
            evidence=urban_evidence,
            warnings=urban_warnings,
        ),
        transition_matrix=matrix,
        land_cover_conversion_interpretation=(
            "possible land-cover conversion"
            if conversion_area_m2 is not None and conversion_area_m2 > 0
            else "insufficient evidence"
        ),
        land_cover_conversion_area=(
            _area_measurement(conversion_area_m2)
            if conversion_area_m2 is not None
            else None
        ),
        possible_vegetation_or_bare_to_built_area=(
            _area_measurement(
                sum(
                    transition.area.hectares * 10_000
                    for row in matrix.rows
                    if row.source_class_id in VEGETATION_OR_BARE_CLASS_IDS
                    for transition in row.transitions
                    if transition.target_class_id == BUILT_CLASS_ID
                )
            )
            if matrix is not None
            else None
        ),
        important_transitions=important_transitions,
        interpretation_note=INTERPRETATION_NOTE,
        warnings=warnings,
    )
