from datetime import datetime, timezone
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.schemas.analyses import (
    AnalysisAffectedArea,
    AnalysisDataQuality,
    AnalysisEvidenceInformation,
    AnalysisMapLayer,
    AnalysisPeriod,
    AnalysisRequest,
    AnalysisResponse,
    AnalysisSpatialResolution,
    DynamicWorldObservationQuality,
)
from app.schemas.analysis import (
    SatelliteRetrievalRequest,
    estimate_polygon_area_square_kilometres,
)
from app.schemas.satellite import SatelliteComparisonResponse
from app.services.analysis_store import save_analysis
from app.services.satellite_service import retrieve_sentinel2_comparison
from app.services.satellite_grid import (
    DYNAMIC_WORLD_RESOLUTION_METERS,
    OUTPUT_CRS,
    OUTPUT_RESOLUTION_METERS,
)

SENTINEL_2_DATASET = "COPERNICUS/S2_SR_HARMONIZED"
DYNAMIC_WORLD_DATASET = "GOOGLE/DYNAMICWORLD/V1"
IMPORTANT_LIMITATIONS = [
    "Satellite observations measure surface conditions and do not establish the cause of observed changes.",
    "Dynamic World land-cover values are model probabilities and are not calibrated accuracy guarantees.",
    "Different seasonal observation windows can influence index and land-cover comparisons.",
    "Earth Engine map tile URLs are temporary and may expire after the analysis is created.",
    "A null module result means that module was not requested; it is not evidence of no environmental change.",
]


def _satellite_request(request: AnalysisRequest) -> SatelliteRetrievalRequest:
    return SatelliteRetrievalRequest(
        area_of_interest=request.area_of_interest,
        baseline_period=request.baseline_period(),
        comparison_period=request.comparison_period(),
        thresholds=request.thresholds,
        dynamic_world_quality=request.dynamic_world_quality,
        change_detection=request.change_detection,
    )


def _map_layer(
    name: str,
    period: AnalysisPeriod | None,
    layer: BaseModel,
) -> AnalysisMapLayer:
    serialized = layer.model_dump()
    return AnalysisMapLayer(
        name=name,
        period=period,
        tile_url_template=serialized["tile_url_template"],
        attribution=serialized["attribution"],
        min_zoom=serialized["min_zoom"],
        max_zoom=serialized["max_zoom"],
        visualization_min=serialized.get("visualization_min"),
        visualization_max=serialized.get("visualization_max"),
        palette=serialized.get("palette"),
    )


def _map_layers(
    satellite: SatelliteComparisonResponse,
    requested_modules: set[str],
) -> list[AnalysisMapLayer]:
    layers = [
        _map_layer("Sentinel-2 true color", "baseline", satellite.baseline.map_layer),
        _map_layer(
            "Sentinel-2 true color",
            "comparison",
            satellite.comparison.map_layer,
        ),
    ]
    if satellite.indexes is not None and "indices" in requested_modules:
        for comparison in satellite.indexes:
            for result in (comparison.baseline, comparison.comparison):
                layers.append(
                    _map_layer(
                        comparison.name,
                        result.period,
                        result.map_layer,
                    )
                )
    if satellite.dynamic_world is not None and "land_cover" in requested_modules:
        for period in (
            satellite.dynamic_world.baseline,
            satellite.dynamic_world.comparison,
        ):
            if period is not None:
                layers.append(
                    _map_layer("Dynamic World land cover", period.period, period.label_map_layer)
                )
                layers.append(
                    _map_layer(
                        "Dynamic World top-class probability",
                        period.period,
                        period.probability_map_layer,
                    )
                )
    if satellite.change_detection is not None:
        for name, layer in (
            ("NDVI change", satellite.change_detection.vegetation.ndvi_change_map),
            (
                "Possible vegetation decline",
                satellite.change_detection.vegetation.possible_decline_map,
            ),
            (
                "Persistent vegetation loss",
                satellite.change_detection.vegetation.persistent_loss_map,
            ),
            ("NDBI change", satellite.change_detection.urban.ndbi_change_map),
            (
                "Built probability change",
                satellite.change_detection.urban.built_probability_change_map,
            ),
            ("Potential built-up expansion", satellite.change_detection.urban.expansion_map),
        ):
            if layer is not None:
                layers.append(_map_layer(name, "change", layer))
    return layers


def _affected_area(satellite: SatelliteComparisonResponse) -> AnalysisAffectedArea:
    change = satellite.change_detection
    if change is None:
        return AnalysisAffectedArea()
    return AnalysisAffectedArea(
        possible_vegetation_decline=change.vegetation.possible_decline_area,
        persistent_vegetation_loss=change.vegetation.persistent_loss_area,
        potential_built_up_expansion=change.urban.potential_expansion_area,
        persistent_built_up_expansion=change.urban.persistent_expansion_area,
        land_cover_conversion=change.land_cover_conversion_area,
        vegetation_or_bare_to_built=change.possible_vegetation_or_bare_to_built_area,
    )


def _index_result(satellite: SatelliteComparisonResponse, name: str):
    if satellite.indexes is None:
        return None
    return next(
        (index for index in satellite.indexes if index.name == name),
        None,
    )


def _quality_warnings(satellite: SatelliteComparisonResponse) -> list[str]:
    warnings = [
        *satellite.warnings,
        *satellite.baseline.warnings,
        *satellite.comparison.warnings,
    ]
    if satellite.dynamic_world is not None:
        warnings.extend(satellite.dynamic_world.warnings)
        if satellite.dynamic_world.baseline is not None:
            warnings.extend(satellite.dynamic_world.baseline.warnings)
        if satellite.dynamic_world.comparison is not None:
            warnings.extend(satellite.dynamic_world.comparison.warnings)
    if satellite.change_detection is not None:
        warnings.extend(satellite.change_detection.warnings)
    return list(dict.fromkeys(warnings))


def create_analysis(
    request: AnalysisRequest,
    *,
    analysis_id: UUID | None = None,
) -> AnalysisResponse:
    requested_modules = set(request.requested_analysis_modules)
    satellite = retrieve_sentinel2_comparison(
        _satellite_request(request),
        requested_modules=requested_modules,
    )
    sources = [SENTINEL_2_DATASET]
    if requested_modules & {"land_cover", "change_detection"}:
        sources.append(DYNAMIC_WORLD_DATASET)
    change = satellite.change_detection
    response = AnalysisResponse(
        analysis_id=analysis_id or uuid4(),
        created_at=datetime.now(timezone.utc),
        selected_region=request.area_of_interest,
        baseline_period=request.baseline_period(),
        comparison_period=request.comparison_period(),
        requested_analysis_modules=request.requested_analysis_modules,
        satellite_sources=sources,
        selected_region_area_square_kilometres=(
            estimate_polygon_area_square_kilometres(
                request.area_of_interest.coordinates
            )
        ),
        spatial_resolution=AnalysisSpatialResolution(
            output_crs=OUTPUT_CRS,
            sentinel2_composite_m=OUTPUT_RESOLUTION_METERS,
            dynamic_world_summary_m=(
                DYNAMIC_WORLD_RESOLUTION_METERS
                if requested_modules & {"land_cover", "change_detection"}
                else None
            ),
            change_detection_m=(
                OUTPUT_RESOLUTION_METERS
                if "change_detection" in requested_modules
                else None
            ),
        ),
        data_quality=AnalysisDataQuality(
            sentinel2_baseline=satellite.baseline,
            sentinel2_comparison=satellite.comparison,
            dynamic_world_baseline=DynamicWorldObservationQuality.from_period(
                satellite.dynamic_world.baseline
                if satellite.dynamic_world is not None
                else None
            ),
            dynamic_world_comparison=DynamicWorldObservationQuality.from_period(
                satellite.dynamic_world.comparison
                if satellite.dynamic_world is not None
                else None
            ),
            warnings=_quality_warnings(satellite),
        ),
        ndvi_results=_index_result(satellite, "NDVI"),
        ndbi_results=_index_result(satellite, "NDBI"),
        ndmi_results=_index_result(satellite, "NDMI"),
        land_cover_distribution=(
            satellite.dynamic_world
            if "land_cover" in requested_modules
            else None
        ),
        change_detection_results=change,
        affected_area=_affected_area(satellite),
        map_layers=_map_layers(satellite, requested_modules),
        evidence_information=AnalysisEvidenceInformation(
            vegetation=change.vegetation.evidence if change is not None else None,
            urban=change.urban.evidence if change is not None else None,
            interpretation_note=change.interpretation_note if change is not None else None,
        ),
        important_limitations=IMPORTANT_LIMITATIONS,
    )
    save_analysis(response)
    return response
