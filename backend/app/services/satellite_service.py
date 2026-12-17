import logging
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import ee
from google.api_core.exceptions import DeadlineExceeded
from google.api_core.exceptions import GoogleAPICallError
from googleapiclient.errors import HttpError
from requests.exceptions import RequestException, Timeout

from app.schemas.analysis import (
    ObservationPeriod,
    SatelliteRetrievalRequest,
)
from app.schemas.satellite import (
    ObservationMetadata,
    SatelliteComparisonResponse,
    SatelliteMapLayer,
)
from app.services.analysis_service import (
    IndexAnalysisError,
    calculate_index_comparisons,
)
from app.services.change_detection_service import (
    ChangeDetectionError,
    analyze_environmental_change,
)
from app.services.earth_engine_service import (
    EarthEngineUnavailableError,
    initialize_earth_engine,
)
from app.services.land_cover_service import (
    LandCoverAnalysisError,
    retrieve_dynamic_world_analysis,
)
from app.services.satellite_grid import (
    MAX_PIXELS,
    OUTPUT_CRS,
    OUTPUT_RESOLUTION_METERS,
)

logger = logging.getLogger(__name__)

SENTINEL_2_DATASET = "COPERNICUS/S2_SR_HARMONIZED"
MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD = 3
LOW_COVERAGE_WARNING_THRESHOLD_PERCENT = 80.0
MASKED_SCL_CLASSES = [0, 1, 2, 3, 7, 8, 9, 10, 11]
VALID_SCL_CLASSES = [4, 5, 6]
COMPOSITE_BANDS = [
    "B2",
    "B3",
    "B4",
    "B5",
    "B6",
    "B7",
    "B8",
    "B8A",
    "B11",
    "B12",
]
NATIVE_BAND_RESOLUTIONS_METERS = {
    "B2": 10,
    "B3": 10,
    "B4": 10,
    "B5": 20,
    "B6": 20,
    "B7": 20,
    "B8": 10,
    "B8A": 20,
    "B11": 20,
    "B12": 20,
}
VISUALIZATION_PARAMETERS = {
    "bands": ["B4", "B3", "B2"],
    "min": 0,
    "max": 3000,
    "gamma": 1.15,
}
MAP_ATTRIBUTION = "Sentinel-2 © Copernicus; map service © Google Earth Engine"


class SatelliteRetrievalError(Exception):
    """Raised when Earth Engine cannot return valid Sentinel-2 results."""


class InsufficientSatelliteObservationsError(SatelliteRetrievalError):
    """Raised when a requested period has no usable Sentinel-2 observations."""


class SatelliteRetrievalTimeoutError(SatelliteRetrievalError):
    """Raised when an Earth Engine request exceeds its network deadline."""


@dataclass(frozen=True)
class _PeriodRetrieval:
    metadata: ObservationMetadata
    composite: ee.Image


def _mask_sentinel2_clouds(image: ee.Image) -> ee.Image:
    scene_classification = image.select("SCL")
    valid_pixels = scene_classification.remap(
        VALID_SCL_CLASSES,
        [1, 1, 1],
        defaultValue=0,
    ).eq(1)
    return image.updateMask(valid_pixels)


def _timestamp_to_date(timestamp: Any) -> date | None:
    if timestamp is None:
        return None
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise SatelliteRetrievalError(
            "Earth Engine returned invalid Sentinel-2 observation metadata."
        )
    return datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).date()


def _coverage_statistics(
    masked_collection: ee.ImageCollection,
    geometry: ee.Geometry,
) -> dict[str, Any]:
    observation_count = (
        masked_collection.select("B2")
        .count()
        .setDefaultProjection(crs=OUTPUT_CRS, scale=OUTPUT_RESOLUTION_METERS)
        .unmask(0, False)
    )
    valid_coverage = observation_count.gt(0).rename("valid_coverage")
    observation_count = observation_count.rename("valid_observations")
    return (
        valid_coverage.addBands(observation_count)
        .reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=geometry,
            crs=OUTPUT_CRS,
            scale=OUTPUT_RESOLUTION_METERS,
            maxPixels=MAX_PIXELS,
        )
        .getInfo()
    )


def _retrieve_period(
    geometry: ee.Geometry,
    period: ObservationPeriod,
    period_name: str,
) -> _PeriodRetrieval:
    end_exclusive = period.end_date + timedelta(days=1)
    source_collection = (
        ee.ImageCollection(SENTINEL_2_DATASET)
        .filterBounds(geometry)
        .filterDate(period.start_date.isoformat(), end_exclusive.isoformat())
    )
    scene_metadata = ee.Dictionary(
        {
            "image_count": source_collection.size(),
            "first_timestamp": source_collection.aggregate_min("system:time_start"),
            "last_timestamp": source_collection.aggregate_max("system:time_start"),
            "mean_scene_cloud_cover": source_collection.aggregate_mean(
                "CLOUDY_PIXEL_PERCENTAGE"
            ),
        }
    ).getInfo()
    if not isinstance(scene_metadata, dict):
        raise SatelliteRetrievalError(
            f"Earth Engine returned invalid metadata for the {period_name} period."
        )

    try:
        image_count = int(scene_metadata["image_count"])
    except (KeyError, TypeError, ValueError) as error:
        raise SatelliteRetrievalError(
            f"Earth Engine returned invalid image counts for the {period_name} period."
        ) from error

    if image_count == 0:
        raise InsufficientSatelliteObservationsError(
            f"No Sentinel-2 observations intersect the AOI during the "
            f"{period_name} period ({period.start_date} to {period.end_date})."
        )

    masked_collection = source_collection.map(_mask_sentinel2_clouds)
    coverage = _coverage_statistics(masked_collection, geometry)
    if not isinstance(coverage, dict):
        raise SatelliteRetrievalError(
            f"Earth Engine returned invalid coverage for the {period_name} period."
        )

    try:
        valid_coverage_fraction = float(coverage["valid_coverage"])
        mean_valid_observations = float(coverage["valid_observations"])
    except (KeyError, TypeError, ValueError) as error:
        raise SatelliteRetrievalError(
            f"Earth Engine returned incomplete coverage for the {period_name} period."
        ) from error

    if not 0 <= valid_coverage_fraction <= 1 or mean_valid_observations < 0:
        raise SatelliteRetrievalError(
            f"Earth Engine returned out-of-range coverage for the {period_name} period."
        )
    if valid_coverage_fraction == 0:
        raise InsufficientSatelliteObservationsError(
            f"No valid Sentinel-2 pixels remain after SCL masking for the "
            f"{period_name} period."
        )

    warnings: list[str] = []
    if image_count < MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD:
        warnings.append(
            f"Only {image_count} candidate image(s) are available for the "
            f"{period_name} period; the seasonal composite may be less robust."
        )

    valid_coverage_percent = valid_coverage_fraction * 100
    if valid_coverage_percent < LOW_COVERAGE_WARNING_THRESHOLD_PERCENT:
        warnings.append(
            f"Valid observations cover {valid_coverage_percent:.1f}% of the AOI "
            f"for the {period_name} period, below the "
            f"{LOW_COVERAGE_WARNING_THRESHOLD_PERCENT:.0f}% warning threshold."
        )

    composite = (
        masked_collection.select(COMPOSITE_BANDS)
        .median()
        .setDefaultProjection(crs=OUTPUT_CRS, scale=OUTPUT_RESOLUTION_METERS)
        .clip(geometry)
    )
    map_id = composite.visualize(**VISUALIZATION_PARAMETERS).getMapId()
    tile_fetcher = map_id.get("tile_fetcher")
    tile_url_template = getattr(tile_fetcher, "url_format", None)
    if not isinstance(tile_url_template, str) or not tile_url_template:
        raise SatelliteRetrievalError(
            f"Earth Engine did not return a map tile URL for the {period_name} period."
        )

    cloud_cover = scene_metadata.get("mean_scene_cloud_cover")
    return _PeriodRetrieval(
        metadata=ObservationMetadata(
            start_date=period.start_date,
            end_date=period.end_date,
            available_image_count=image_count,
            first_observation_date=_timestamp_to_date(
                scene_metadata.get("first_timestamp")
            ),
            last_observation_date=_timestamp_to_date(
                scene_metadata.get("last_timestamp")
            ),
            mean_scene_cloud_cover_percent=(
                float(cloud_cover) if cloud_cover is not None else None
            ),
            valid_coverage_percent=valid_coverage_percent,
            mean_valid_observations_per_pixel=mean_valid_observations,
            map_layer=SatelliteMapLayer(
                tile_url_template=tile_url_template,
                attribution=MAP_ATTRIBUTION,
            ),
            warnings=warnings,
        ),
        composite=composite,
    )


def _seasonal_windows_match(
    baseline: ObservationPeriod,
    comparison: ObservationPeriod,
) -> bool:
    return (
        baseline.start_date.month,
        baseline.start_date.day,
        baseline.end_date.month,
        baseline.end_date.day,
    ) == (
        comparison.start_date.month,
        comparison.start_date.day,
        comparison.end_date.month,
        comparison.end_date.day,
    )


def retrieve_sentinel2_comparison(
    request: SatelliteRetrievalRequest,
    requested_modules: Collection[str] | None = None,
) -> SatelliteComparisonResponse:
    try:
        initialize_earth_engine()
        modules = (
            {"indices", "land_cover", "change_detection"}
            if requested_modules is None
            else set(requested_modules)
        )
        geometry = ee.Geometry.Polygon(
            request.area_of_interest.coordinates,
            proj="EPSG:4326",
            geodesic=False,
        )
        seasonal_windows_match = _seasonal_windows_match(
            request.baseline_period,
            request.comparison_period,
        )
        warnings = [] if seasonal_windows_match else [
            "The observation periods use different calendar-season windows; "
            "differences may partly reflect seasonal effects."
        ]
        baseline = _retrieve_period(
            geometry,
            request.baseline_period,
            "baseline",
        )
        comparison = _retrieve_period(
            geometry,
            request.comparison_period,
            "comparison",
        )
        indexes = (
            calculate_index_comparisons(
                baseline_composite=baseline.composite,
                comparison_composite=comparison.composite,
                geometry=geometry,
                baseline_period=request.baseline_period,
                comparison_period=request.comparison_period,
                thresholds=request.thresholds,
            )
            if "indices" in modules
            else None
        )
        dynamic_world_analysis = (
            retrieve_dynamic_world_analysis(request)
            if {"land_cover", "change_detection"} & modules
            else None
        )
        change_detection = (
            analyze_environmental_change(
                request=request,
                geometry=geometry,
                baseline_sentinel_composite=baseline.composite,
                comparison_sentinel_composite=comparison.composite,
                baseline_sentinel_metadata=baseline.metadata,
                comparison_sentinel_metadata=comparison.metadata,
                dynamic_world=dynamic_world_analysis,
                seasonal_windows_match=seasonal_windows_match,
            )
            if "change_detection" in modules and dynamic_world_analysis is not None
            else None
        )
        return SatelliteComparisonResponse(
            dataset=SENTINEL_2_DATASET,
            composite_method="median",
            composite_bands=COMPOSITE_BANDS,
            native_band_resolutions_m=NATIVE_BAND_RESOLUTIONS_METERS,
            cloud_mask_method=(
                "Sentinel-2 Scene Classification Layer; retain vegetation, "
                "bare-soil, and water classes only."
            ),
            masked_scl_classes=MASKED_SCL_CLASSES,
            output_crs=OUTPUT_CRS,
            output_resolution_m=OUTPUT_RESOLUTION_METERS,
            seasonal_windows_match=seasonal_windows_match,
            minimum_image_count_warning_threshold=(
                MINIMUM_IMAGE_COUNT_WARNING_THRESHOLD
            ),
            low_coverage_warning_threshold_percent=(
                LOW_COVERAGE_WARNING_THRESHOLD_PERCENT
            ),
            warnings=warnings,
            baseline=baseline.metadata,
            comparison=comparison.metadata,
            indexes=indexes,
            dynamic_world=(
                dynamic_world_analysis.response
                if dynamic_world_analysis is not None
                else None
            ),
            change_detection=change_detection,
        )
    except (
        EarthEngineUnavailableError,
        InsufficientSatelliteObservationsError,
        SatelliteRetrievalError,
    ):
        raise
    except IndexAnalysisError as error:
        logger.exception("Environmental index calculation failed.")
        raise SatelliteRetrievalError(
            "Environmental index calculation failed. Check Earth Engine availability and try again."
        ) from error
    except LandCoverAnalysisError as error:
        logger.exception("Dynamic World land-cover analysis failed.")
        raise SatelliteRetrievalError(
            "Dynamic World land-cover analysis failed. Check Earth Engine availability and try again."
        ) from error
    except ChangeDetectionError as error:
        logger.exception("Environmental change analysis failed.")
        raise SatelliteRetrievalError(
            "Environmental change analysis failed. Check Earth Engine availability and try again."
        ) from error
    except (Timeout, TimeoutError, DeadlineExceeded) as error:
        logger.warning("Satellite retrieval timed out (%s).", type(error).__name__)
        raise SatelliteRetrievalTimeoutError(
            "Satellite analysis timed out while waiting for Earth Engine."
        ) from error
    except (
        ee.EEException,
        GoogleAPICallError,
        HttpError,
        RequestException,
        OSError,
    ) as error:
        logger.exception("Satellite retrieval failed during Earth Engine computation.")
        raise SatelliteRetrievalError(
            "Satellite retrieval failed during Earth Engine computation "
            f"({type(error).__name__}). See backend logs for the full diagnostic."
        ) from error
