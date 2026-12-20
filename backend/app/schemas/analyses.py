from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.analysis import (
    DynamicWorldQualityOptions,
    EnvironmentalIndexThresholds,
    GeoJSONPolygon,
    ObservationPeriod,
)
from app.schemas.change_detection import (
    AreaMeasurement,
    ChangeDetectionParameters,
    EnvironmentalChangeResponse,
    EvidenceAssessment,
)
from app.schemas.indices import EnvironmentalIndexComparison
from app.schemas.land_cover import (
    DynamicWorldComparisonResponse,
    DynamicWorldPeriodSummary,
)
from app.schemas.satellite import ObservationMetadata

AnalysisModule = Literal["indices", "land_cover", "change_detection"]
AnalysisPeriod = Literal["baseline", "comparison", "change"]
DEFAULT_ANALYSIS_MODULES: list[AnalysisModule] = [
    "indices",
    "land_cover",
    "change_detection",
]


class AnalysisRequest(BaseModel):
    area_of_interest: GeoJSONPolygon
    baseline_start_date: date
    baseline_end_date: date
    comparison_start_date: date
    comparison_end_date: date
    requested_analysis_modules: list[AnalysisModule] = Field(
        default_factory=lambda: DEFAULT_ANALYSIS_MODULES.copy(),
        min_length=1,
    )
    thresholds: EnvironmentalIndexThresholds = Field(
        default_factory=EnvironmentalIndexThresholds
    )
    dynamic_world_quality: DynamicWorldQualityOptions = Field(
        default_factory=DynamicWorldQualityOptions
    )
    change_detection: ChangeDetectionParameters = Field(
        default_factory=ChangeDetectionParameters
    )

    @field_validator("requested_analysis_modules")
    @classmethod
    def validate_unique_modules(
        cls,
        modules: list[AnalysisModule],
    ) -> list[AnalysisModule]:
        if len(modules) != len(set(modules)):
            raise ValueError("requested_analysis_modules must not contain duplicates.")
        return modules

    @model_validator(mode="after")
    def validate_periods(self) -> "AnalysisRequest":
        if self.baseline_start_date > self.baseline_end_date:
            raise ValueError("baseline_start_date must be on or before baseline_end_date.")
        if self.comparison_start_date > self.comparison_end_date:
            raise ValueError(
                "comparison_start_date must be on or before comparison_end_date."
            )
        if self.baseline_end_date >= self.comparison_start_date:
            raise ValueError(
                "The baseline period must end before the comparison period starts."
            )
        if self.comparison_end_date > date.today():
            raise ValueError("Observation periods cannot end in the future.")
        return self

    def baseline_period(self) -> ObservationPeriod:
        return ObservationPeriod(
            start_date=self.baseline_start_date,
            end_date=self.baseline_end_date,
        )

    def comparison_period(self) -> ObservationPeriod:
        return ObservationPeriod(
            start_date=self.comparison_start_date,
            end_date=self.comparison_end_date,
        )


class DynamicWorldObservationQuality(BaseModel):
    candidate_observation_count: int
    first_observation_date: date | None
    last_observation_date: date | None
    mean_source_cloud_cover_percent: float | None
    valid_coverage_percent: float
    mean_contributing_observations_per_valid_pixel: float
    warnings: list[str]

    @classmethod
    def from_period(
        cls,
        period: DynamicWorldPeriodSummary | None,
    ) -> "DynamicWorldObservationQuality | None":
        if period is None:
            return None
        return cls(
            candidate_observation_count=period.candidate_observation_count,
            first_observation_date=period.first_observation_date,
            last_observation_date=period.last_observation_date,
            mean_source_cloud_cover_percent=period.mean_source_cloud_cover_percent,
            valid_coverage_percent=period.valid_coverage_percent,
            mean_contributing_observations_per_valid_pixel=(
                period.mean_contributing_observations_per_valid_pixel
            ),
            warnings=period.warnings,
        )


class AnalysisDataQuality(BaseModel):
    sentinel2_baseline: ObservationMetadata
    sentinel2_comparison: ObservationMetadata
    dynamic_world_baseline: DynamicWorldObservationQuality | None
    dynamic_world_comparison: DynamicWorldObservationQuality | None
    warnings: list[str]


class AnalysisSpatialResolution(BaseModel):
    output_crs: str
    sentinel2_composite_m: int
    dynamic_world_summary_m: int | None
    change_detection_m: int | None


class AnalysisMapLayer(BaseModel):
    name: str
    period: AnalysisPeriod | None
    tile_url_template: str
    attribution: str
    min_zoom: int = 0
    max_zoom: int = 18
    visualization_min: float | None = None
    visualization_max: float | None = None
    palette: list[str] | None = None


class AnalysisAffectedArea(BaseModel):
    possible_vegetation_decline: AreaMeasurement | None = None
    persistent_vegetation_loss: AreaMeasurement | None = None
    potential_built_up_expansion: AreaMeasurement | None = None
    persistent_built_up_expansion: AreaMeasurement | None = None
    land_cover_conversion: AreaMeasurement | None = None
    vegetation_or_bare_to_built: AreaMeasurement | None = None


class AnalysisEvidenceInformation(BaseModel):
    vegetation: EvidenceAssessment | None = None
    urban: EvidenceAssessment | None = None
    interpretation_note: str | None = None


class AnalysisResponse(BaseModel):
    analysis_id: UUID
    created_at: datetime
    selected_region: GeoJSONPolygon
    baseline_period: ObservationPeriod
    comparison_period: ObservationPeriod
    requested_analysis_modules: list[AnalysisModule]
    satellite_sources: list[str]
    selected_region_area_square_kilometres: float
    spatial_resolution: AnalysisSpatialResolution
    data_quality: AnalysisDataQuality
    ndvi_results: EnvironmentalIndexComparison | None
    ndbi_results: EnvironmentalIndexComparison | None
    ndmi_results: EnvironmentalIndexComparison | None
    land_cover_distribution: DynamicWorldComparisonResponse | None
    change_detection_results: EnvironmentalChangeResponse | None
    affected_area: AnalysisAffectedArea
    map_layers: list[AnalysisMapLayer]
    evidence_information: AnalysisEvidenceInformation
    important_limitations: list[str]


class AnalysisHistoryItem(BaseModel):
    analysis_id: UUID
    created_at: datetime
    status: Literal["completed", "failed"]
    failure_code: str | None = None


class AnalysisHistoryResponse(BaseModel):
    analyses: list[AnalysisHistoryItem]
    next_cursor: str | None


class ArtifactMetadataResponse(BaseModel):
    backend: Literal["local", "s3"]
    bucket: str | None
    key: str
    content_type: str
    content_length: int
    etag: str
    version_id: str | None
    download_reference: str
    download_expires_in_seconds: int | None
