import logging
import math
from collections.abc import Sequence
from typing import Any

import ee
from google.api_core.exceptions import DeadlineExceeded, GoogleAPICallError
from googleapiclient.errors import HttpError
from pydantic import ValidationError
from requests.exceptions import RequestException, Timeout

from app.schemas.analysis import SatelliteRetrievalRequest
from app.schemas.change_detection import AreaMeasurement
from app.schemas.land_cover import DYNAMIC_WORLD_CLASS_NAMES
from app.schemas.land_cover_transitions import (
    DynamicWorldTransitionAreaSummary,
    DynamicWorldTransitionRequest,
    DynamicWorldTransitionResponse,
    LandCoverTransition,
    LandCoverTransitionMatrixRow,
    TransitionPriority,
    transition_map_palette,
)
from app.services import land_cover_service
from app.services.earth_engine_service import (
    EarthEngineUnavailableError,
    initialize_earth_engine,
)
from app.services.land_cover_service import (
    DYNAMIC_WORLD_DATASET,
    PROBABILITY_BANDS,
    DynamicWorldAnalysisResult,
    DynamicWorldPeriodProducts,
    LandCoverAnalysisError,
)
from app.services.satellite_grid import (
    DYNAMIC_WORLD_RESOLUTION_METERS,
    OUTPUT_CRS,
)

logger = logging.getLogger(__name__)

TRANSITION_INTERPRETATION_NOTE = (
    "Transitions compare the dominant class in the period-mean Dynamic World "
    "probability bands, and only pixels valid in both periods are counted. "
    "These are model-derived class changes; a transition does not establish "
    "deforestation, construction, environmental damage, intent, or cause."
)
COMMON_COVERAGE_WARNING_THRESHOLD_PERCENT = 80.0
MAX_RANKED_TRANSITIONS = 20

_PRIORITY_TRANSITION_PAIRS: dict[tuple[int, int], tuple[TransitionPriority, ...]] = {
    (1, 6): ("trees_to_built",),
    (1, 7): ("trees_to_bare_ground",),
    (2, 6): ("grass_to_built",),
    (4, 6): ("crops_to_built",),
}
_PRIORITY_TRANSITION_PAIRS.update(
    {
        **{(class_id, 7): ("vegetation_to_bare_ground",) for class_id in (1, 2, 3, 4, 5)},
        **{(7, class_id): ("bare_ground_to_vegetation",) for class_id in (1, 2, 3, 4, 5)},
        **{(6, class_id): ("built_area_to_vegetation",) for class_id in (1, 2, 3, 4, 5)},
    }
)


class LandCoverTransitionAnalysisError(Exception):
    """Raised when Earth Engine cannot return valid transition analysis results."""


class LandCoverTransitionTimeoutError(LandCoverTransitionAnalysisError):
    """Raised when an Earth Engine transition request exceeds its deadline."""


def _validate_grid_shapes(
    *grids: Sequence[Sequence[Any]],
) -> tuple[int, int]:
    if not grids or not grids[0] or not grids[0][0]:
        raise ValueError("Class and pixel-area grids must be non-empty.")
    rows = len(grids[0])
    columns = len(grids[0][0])
    if any(
        len(grid) != rows or any(len(row) != columns for row in grid)
        for grid in grids
    ):
        raise ValueError("Class and pixel-area grids must have matching dimensions.")
    return rows, columns


def encode_transition_grid(
    baseline_classes: Sequence[Sequence[int | None]],
    comparison_classes: Sequence[Sequence[int | None]],
    baseline_valid: Sequence[Sequence[bool]] | None = None,
    comparison_valid: Sequence[Sequence[bool]] | None = None,
) -> list[list[int | None]]:
    grids: list[Sequence[Sequence[Any]]] = [
        baseline_classes,
        comparison_classes,
    ]
    if baseline_valid is not None:
        grids.append(baseline_valid)
    if comparison_valid is not None:
        grids.append(comparison_valid)
    rows, columns = _validate_grid_shapes(*grids)

    encoded: list[list[int | None]] = []
    for row_index in range(rows):
        encoded_row: list[int | None] = []
        for column_index in range(columns):
            baseline_class = baseline_classes[row_index][column_index]
            comparison_class = comparison_classes[row_index][column_index]
            baseline_is_valid = (
                baseline_valid is None or baseline_valid[row_index][column_index]
            )
            comparison_is_valid = (
                comparison_valid is None
                or comparison_valid[row_index][column_index]
            )
            if (
                baseline_class is None
                or comparison_class is None
                or not baseline_is_valid
                or not comparison_is_valid
            ):
                encoded_row.append(None)
                continue
            for class_id in (baseline_class, comparison_class):
                if (
                    isinstance(class_id, bool)
                    or not isinstance(class_id, int)
                    or not 0 <= class_id <= 8
                ):
                    raise ValueError("Dynamic World class IDs must be integers from 0 to 8.")
            encoded_row.append(baseline_class * 9 + comparison_class)
        encoded.append(encoded_row)
    return encoded


def summarize_transition_grid(
    baseline_classes: Sequence[Sequence[int | None]],
    comparison_classes: Sequence[Sequence[int | None]],
    pixel_areas_m2: Sequence[Sequence[float]],
    baseline_valid: Sequence[Sequence[bool]] | None = None,
    comparison_valid: Sequence[Sequence[bool]] | None = None,
) -> dict[str, Any]:
    grids: list[Sequence[Sequence[Any]]] = [
        baseline_classes,
        comparison_classes,
        pixel_areas_m2,
    ]
    if baseline_valid is not None:
        grids.append(baseline_valid)
    if comparison_valid is not None:
        grids.append(comparison_valid)
    rows, columns = _validate_grid_shapes(*grids)
    transition_codes = encode_transition_grid(
        baseline_classes,
        comparison_classes,
        baseline_valid,
        comparison_valid,
    )
    transition_areas_m2 = {code: 0.0 for code in range(81)}
    baseline_area_m2 = 0.0
    comparison_area_m2 = 0.0
    common_area_m2 = 0.0

    for row_index in range(rows):
        for column_index in range(columns):
            pixel_area = pixel_areas_m2[row_index][column_index]
            if (
                isinstance(pixel_area, bool)
                or not isinstance(pixel_area, (int, float))
                or not math.isfinite(pixel_area)
                or pixel_area <= 0
            ):
                raise ValueError("Pixel areas must be finite and greater than zero.")
            baseline_class = baseline_classes[row_index][column_index]
            comparison_class = comparison_classes[row_index][column_index]
            baseline_is_valid = (
                baseline_class is not None
                and (
                    baseline_valid is None
                    or baseline_valid[row_index][column_index]
                )
            )
            comparison_is_valid = (
                comparison_class is not None
                and (
                    comparison_valid is None
                    or comparison_valid[row_index][column_index]
                )
            )
            if baseline_is_valid:
                baseline_area_m2 += pixel_area
            if comparison_is_valid:
                comparison_area_m2 += pixel_area
            transition_code = transition_codes[row_index][column_index]
            if transition_code is not None:
                common_area_m2 += pixel_area
                transition_areas_m2[transition_code] += pixel_area

    return {
        "baseline_valid_area_m2": baseline_area_m2,
        "comparison_valid_area_m2": comparison_area_m2,
        "common_valid_area_m2": common_area_m2,
        "transition_areas_m2": transition_areas_m2,
    }


def _as_area_m2(statistics: Any, key: str) -> float:
    if not isinstance(statistics, dict):
        raise LandCoverTransitionAnalysisError(
            "Earth Engine returned invalid Dynamic World transition area statistics."
        )
    value = statistics.get(key)
    if isinstance(value, bool):
        raise LandCoverTransitionAnalysisError(
            f"Earth Engine returned invalid area for {key}."
        )
    try:
        area = float(value)
    except (TypeError, ValueError) as error:
        raise LandCoverTransitionAnalysisError(
            f"Earth Engine returned invalid area for {key}."
        ) from error
    if not math.isfinite(area) or area < 0:
        raise LandCoverTransitionAnalysisError(
            f"Earth Engine returned invalid area for {key}."
        )
    return area


def _area_measurement(area_m2: float) -> AreaMeasurement:
    return AreaMeasurement(
        hectares=area_m2 / 10_000,
        square_kilometres=area_m2 / 1_000_000,
    )


def _validate_area_relationships(
    *,
    study_area_m2: float,
    baseline_area_m2: float,
    comparison_area_m2: float,
    common_area_m2: float,
    transition_area_m2: float,
) -> None:
    tolerance = max(0.01, study_area_m2 * 1e-6)
    if study_area_m2 <= 0:
        raise LandCoverTransitionAnalysisError(
            "Earth Engine returned a non-positive study-region area."
        )
    if baseline_area_m2 > study_area_m2 + tolerance:
        raise LandCoverTransitionAnalysisError(
            "Baseline valid area exceeds the study-region area."
        )
    if comparison_area_m2 > study_area_m2 + tolerance:
        raise LandCoverTransitionAnalysisError(
            "Comparison valid area exceeds the study-region area."
        )
    if common_area_m2 > min(baseline_area_m2, comparison_area_m2) + tolerance:
        raise LandCoverTransitionAnalysisError(
            "Common valid area exceeds a period's valid area."
        )
    if abs(transition_area_m2 - common_area_m2) > max(0.01, common_area_m2 * 1e-6):
        raise LandCoverTransitionAnalysisError(
            "Transition areas do not conserve the common valid-pixel area."
        )


def _valid_probability_mask(probability_image: ee.Image) -> ee.Image:
    return (
        probability_image.select(PROBABILITY_BANDS)
        .mask()
        .reduce(ee.Reducer.min())
        .gt(0)
    )


def _dominant_probability_class(
    probability_image: ee.Image,
    common_valid_mask: ee.Image,
) -> ee.Image:
    return (
        probability_image.select(PROBABILITY_BANDS)
        .toArray()
        .arrayArgmax()
        .arrayGet([0])
        .toInt16()
        .updateMask(common_valid_mask)
        .rename("dominant_class")
    )


def _append_band(image: ee.Image, band: ee.Image) -> ee.Image:
    return image.addBands(band)


def _area_statistics_image(
    baseline: DynamicWorldPeriodProducts,
    comparison: DynamicWorldPeriodProducts,
    common_valid_mask: ee.Image,
    transition_code_image: ee.Image,
) -> ee.Image:
    pixel_area = ee.Image.pixelArea()
    baseline_mask = _valid_probability_mask(baseline.mean_probability_image)
    comparison_mask = _valid_probability_mask(comparison.mean_probability_image)
    bands = [
        pixel_area.rename("study_region_m2"),
        pixel_area.updateMask(baseline_mask)
        .unmask(0, False)
        .rename("baseline_valid_area_m2"),
        pixel_area.updateMask(comparison_mask)
        .unmask(0, False)
        .rename("comparison_valid_area_m2"),
        pixel_area.updateMask(common_valid_mask)
        .unmask(0, False)
        .rename("common_valid_area_m2"),
    ]
    for transition_code in range(81):
        transition_mask = common_valid_mask.And(
            transition_code_image.eq(transition_code)
        )
        bands.append(
            pixel_area.updateMask(transition_mask)
            .unmask(0, False)
            .rename(f"transition_{transition_code}_m2")
        )
    result = bands[0]
    for band in bands[1:]:
        result = _append_band(result, band)
    return result


def _area_only_statistics(geometry: ee.Geometry) -> dict[str, Any]:
    result = land_cover_service._reduce_region(
        ee.Image.pixelArea().rename("study_region_m2"),
        ee.Reducer.sum(),
        geometry,
    ).getInfo()
    _as_area_m2(result, "study_region_m2")
    return result


def _build_transition(
    transition_code: int,
    area_m2: float,
    common_area_m2: float,
) -> LandCoverTransition:
    baseline_class_id, comparison_class_id = divmod(transition_code, 9)
    baseline_class = DYNAMIC_WORLD_CLASS_NAMES[baseline_class_id]
    comparison_class = DYNAMIC_WORLD_CLASS_NAMES[comparison_class_id]
    return LandCoverTransition(
        transition_code=transition_code,
        baseline_class_id=baseline_class_id,
        baseline_class=baseline_class,
        comparison_class_id=comparison_class_id,
        comparison_class=comparison_class,
        transition_name=f"{baseline_class} to {comparison_class}",
        area=_area_measurement(area_m2),
        percentage_of_common_valid_area=(
            area_m2 / common_area_m2 * 100 if common_area_m2 > 0 else 0
        ),
        priority_categories=list(
            _PRIORITY_TRANSITION_PAIRS.get(
                (baseline_class_id, comparison_class_id),
                (),
            )
        ),
    )


def _area_summary(
    *,
    study_area_m2: float,
    baseline_area_m2: float | None,
    comparison_area_m2: float | None,
    common_area_m2: float,
    transition_area_m2: float | None,
) -> DynamicWorldTransitionAreaSummary:
    if study_area_m2 <= 0:
        raise LandCoverTransitionAnalysisError(
            "Earth Engine returned a non-positive study-region area."
        )
    coverage = common_area_m2 / study_area_m2 * 100
    if coverage > 100:
        if coverage > 100 + 1e-6:
            raise LandCoverTransitionAnalysisError(
                "Common valid coverage exceeds the study-region area."
            )
        coverage = 100.0
    return DynamicWorldTransitionAreaSummary(
        study_region_area=_area_measurement(study_area_m2),
        baseline_valid_area=(
            _area_measurement(baseline_area_m2)
            if baseline_area_m2 is not None
            else None
        ),
        comparison_valid_area=(
            _area_measurement(comparison_area_m2)
            if comparison_area_m2 is not None
            else None
        ),
        common_valid_area=_area_measurement(common_area_m2),
        transition_matrix_area=(
            _area_measurement(transition_area_m2)
            if transition_area_m2 is not None
            else None
        ),
        common_valid_coverage_percent=coverage,
    )


def _unavailable_response(
    request: DynamicWorldTransitionRequest,
    analysis: DynamicWorldAnalysisResult,
    geometry: ee.Geometry,
) -> DynamicWorldTransitionResponse:
    study_area_m2 = _as_area_m2(
        _area_only_statistics(geometry),
        "study_region_m2",
    )
    baseline_area_m2 = (
        analysis.baseline.summary.valid_area_hectares * 10_000
        if analysis.baseline is not None
        else None
    )
    comparison_area_m2 = (
        analysis.comparison.summary.valid_area_hectares * 10_000
        if analysis.comparison is not None
        else None
    )
    warnings = list(analysis.response.warnings)
    if analysis.baseline is None or analysis.comparison is None:
        warnings.append(
            "A two-period transition comparison is unavailable because at least "
            "one period has insufficient valid observations."
        )
    return DynamicWorldTransitionResponse(
        dataset=DYNAMIC_WORLD_DATASET,
        output_crs=OUTPUT_CRS,
        output_resolution_m=DYNAMIC_WORLD_RESOLUTION_METERS,
        class_order=list(DYNAMIC_WORLD_CLASS_NAMES),
        probability_bands=PROBABILITY_BANDS,
        study_region=request.study_region(),
        available=False,
        baseline=analysis.response.baseline,
        comparison=analysis.response.comparison,
        areas=_area_summary(
            study_area_m2=study_area_m2,
            baseline_area_m2=baseline_area_m2,
            comparison_area_m2=comparison_area_m2,
            common_area_m2=0,
            transition_area_m2=None,
        ),
        baseline_classification_map_layer=None,
        comparison_classification_map_layer=None,
        transition_map_layer=None,
        interpretation_note=TRANSITION_INTERPRETATION_NOTE,
        warnings=warnings,
    )


def _create_transition_response(
    request: DynamicWorldTransitionRequest,
    analysis: DynamicWorldAnalysisResult,
    geometry: ee.Geometry,
) -> DynamicWorldTransitionResponse:
    baseline = analysis.baseline
    comparison = analysis.comparison
    if baseline is None or comparison is None:
        return _unavailable_response(request, analysis, geometry)

    baseline_valid_mask = _valid_probability_mask(baseline.mean_probability_image)
    comparison_valid_mask = _valid_probability_mask(
        comparison.mean_probability_image
    )
    common_valid_mask = baseline_valid_mask.And(comparison_valid_mask)
    baseline_class = _dominant_probability_class(
        baseline.mean_probability_image,
        common_valid_mask,
    )
    comparison_class = _dominant_probability_class(
        comparison.mean_probability_image,
        common_valid_mask,
    )
    transition_code_image = (
        baseline_class.multiply(9)
        .add(comparison_class)
        .toInt16()
        .updateMask(common_valid_mask)
        .rename("transition_code")
    )
    statistics = land_cover_service._reduce_region(
        _area_statistics_image(
            baseline,
            comparison,
            common_valid_mask,
            transition_code_image,
        ),
        ee.Reducer.sum(),
        geometry,
    ).getInfo()

    study_area_m2 = _as_area_m2(statistics, "study_region_m2")
    baseline_area_m2 = _as_area_m2(statistics, "baseline_valid_area_m2")
    comparison_area_m2 = _as_area_m2(statistics, "comparison_valid_area_m2")
    common_area_m2 = _as_area_m2(statistics, "common_valid_area_m2")
    transition_areas_m2 = {
        code: _as_area_m2(statistics, f"transition_{code}_m2")
        for code in range(81)
    }
    transition_area_sum_m2 = sum(transition_areas_m2.values())
    _validate_area_relationships(
        study_area_m2=study_area_m2,
        baseline_area_m2=baseline_area_m2,
        comparison_area_m2=comparison_area_m2,
        common_area_m2=common_area_m2,
        transition_area_m2=transition_area_sum_m2,
    )
    if common_area_m2 <= 0:
        return DynamicWorldTransitionResponse(
            dataset=DYNAMIC_WORLD_DATASET,
            output_crs=OUTPUT_CRS,
            output_resolution_m=DYNAMIC_WORLD_RESOLUTION_METERS,
            class_order=list(DYNAMIC_WORLD_CLASS_NAMES),
            probability_bands=PROBABILITY_BANDS,
            study_region=request.study_region(),
            available=False,
            baseline=baseline.summary,
            comparison=comparison.summary,
            areas=_area_summary(
                study_area_m2=study_area_m2,
                baseline_area_m2=baseline_area_m2,
                comparison_area_m2=comparison_area_m2,
                common_area_m2=0,
                transition_area_m2=0,
            ),
            baseline_classification_map_layer=None,
            comparison_classification_map_layer=None,
            transition_map_layer=None,
            interpretation_note=TRANSITION_INTERPRETATION_NOTE,
            warnings=[
                *analysis.response.warnings,
                "No pixels have valid Dynamic World observations in both periods; "
                "transition results are unavailable.",
            ],
        )

    transitions = [
        _build_transition(code, transition_areas_m2[code], common_area_m2)
        for code in range(81)
    ]
    matrix_rows = [
        LandCoverTransitionMatrixRow(
            baseline_class_id=class_id,
            baseline_class=DYNAMIC_WORLD_CLASS_NAMES[class_id],
            cells=transitions[class_id * 9 : (class_id + 1) * 9],
        )
        for class_id in range(9)
    ]
    ranked_transitions = sorted(
        (transition for transition in transitions if transition.area.hectares > 0),
        key=lambda transition: transition.area.square_kilometres,
        reverse=True,
    )[:MAX_RANKED_TRANSITIONS]
    priority_transitions = [
        transition
        for transition in transitions
        if transition.priority_categories and transition.area.hectares > 0
    ]
    palette = transition_map_palette()
    warnings = list(analysis.response.warnings)
    coverage_percent = common_area_m2 / study_area_m2 * 100
    if coverage_percent < COMMON_COVERAGE_WARNING_THRESHOLD_PERCENT:
        warnings.append(
            f"Common valid pixels cover {coverage_percent:.1f}% of the study "
            f"region, below the {COMMON_COVERAGE_WARNING_THRESHOLD_PERCENT:.0f}% "
            "screening threshold."
        )

    return DynamicWorldTransitionResponse(
        dataset=DYNAMIC_WORLD_DATASET,
        output_crs=OUTPUT_CRS,
        output_resolution_m=DYNAMIC_WORLD_RESOLUTION_METERS,
        class_order=list(DYNAMIC_WORLD_CLASS_NAMES),
        probability_bands=PROBABILITY_BANDS,
        study_region=request.study_region(),
        available=True,
        baseline=baseline.summary,
        comparison=comparison.summary,
        areas=_area_summary(
            study_area_m2=study_area_m2,
            baseline_area_m2=baseline_area_m2,
            comparison_area_m2=comparison_area_m2,
            common_area_m2=common_area_m2,
            transition_area_m2=transition_area_sum_m2,
        ),
        transition_matrix=matrix_rows,
        ranked_transitions=ranked_transitions,
        priority_transitions=priority_transitions,
        baseline_classification_map_layer=land_cover_service._create_map_layer(
            baseline_class,
            visualization_min=0,
            visualization_max=8,
            palette=land_cover_service.CLASS_PALETTE,
        ),
        comparison_classification_map_layer=land_cover_service._create_map_layer(
            comparison_class,
            visualization_min=0,
            visualization_max=8,
            palette=land_cover_service.CLASS_PALETTE,
        ),
        transition_map_layer=land_cover_service._create_map_layer(
            transition_code_image,
            visualization_min=0,
            visualization_max=80,
            palette=palette,
        ),
        interpretation_note=TRANSITION_INTERPRETATION_NOTE,
        warnings=warnings,
    )


def retrieve_dynamic_world_transition_analysis(
    request: DynamicWorldTransitionRequest,
) -> DynamicWorldTransitionResponse:
    try:
        satellite_request = SatelliteRetrievalRequest(
            area_of_interest=request.resolved_area_of_interest(),
            baseline_period=request.baseline_period,
            comparison_period=request.comparison_period,
            dynamic_world_quality=request.dynamic_world_quality,
        )
        initialize_earth_engine()
        geometry = ee.Geometry.Polygon(
            satellite_request.area_of_interest.coordinates,
            proj="EPSG:4326",
            geodesic=False,
        )
        analysis = land_cover_service.retrieve_dynamic_world_analysis(
            satellite_request,
            include_possible_vegetation_to_built_transitions=False,
        )
        return _create_transition_response(request, analysis, geometry)
    except EarthEngineUnavailableError:
        raise
    except LandCoverTransitionAnalysisError:
        raise
    except LandCoverAnalysisError as error:
        logger.warning(
            "Dynamic World transition analysis failed (%s).",
            type(error).__name__,
        )
        raise LandCoverTransitionAnalysisError(
            "Dynamic World transition analysis failed. Check Earth Engine "
            "availability and try again."
        ) from error
    except (Timeout, TimeoutError, DeadlineExceeded) as error:
        logger.warning(
            "Dynamic World transition analysis timed out (%s).",
            type(error).__name__,
        )
        raise LandCoverTransitionTimeoutError(
            "Dynamic World transition analysis timed out while waiting for Earth Engine."
        ) from error
    except (
        ee.EEException,
        GoogleAPICallError,
        HttpError,
        RequestException,
        OSError,
        ValidationError,
    ) as error:
        logger.warning(
            "Dynamic World transition analysis could not be completed (%s).",
            type(error).__name__,
        )
        raise LandCoverTransitionAnalysisError(
            "Dynamic World transition analysis could not be completed. Check the "
            "study region, Earth Engine access, and backend logs."
        ) from error
