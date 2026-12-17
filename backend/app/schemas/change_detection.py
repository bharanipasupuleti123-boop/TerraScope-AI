from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.indices import PeriodName
from app.schemas.land_cover import DynamicWorldClassName


class ChangeDetectionParameters(BaseModel):
    ndvi_decline_threshold: float = Field(default=0.15, gt=0, le=2, allow_inf_nan=False)
    vegetation_probability_decline_threshold: float = Field(
        default=0.15,
        gt=0,
        le=1,
        allow_inf_nan=False,
    )
    ndbi_increase_threshold: float = Field(default=0.15, gt=0, le=2, allow_inf_nan=False)
    built_probability_increase_threshold: float = Field(
        default=0.15,
        gt=0,
        le=1,
        allow_inf_nan=False,
    )
    minimum_persistent_observations: int = Field(default=3, ge=2)
    minimum_persistence_fraction: float = Field(
        default=0.6,
        gt=0,
        le=1,
        allow_inf_nan=False,
    )
    minimum_valid_coverage_percent: float = Field(
        default=80,
        ge=0,
        le=100,
        allow_inf_nan=False,
    )


class ChangeMapLayer(BaseModel):
    tile_url_template: str
    min_zoom: int = 0
    max_zoom: int = 18
    visualization_min: float
    visualization_max: float
    palette: list[str]
    attribution: str


class ChangePeriodQuality(BaseModel):
    period: PeriodName
    start_date: date
    end_date: date
    sentinel2_observation_count: int = Field(ge=0)
    sentinel2_first_observation_date: date | None
    sentinel2_last_observation_date: date | None
    sentinel2_mean_scene_cloud_cover_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    sentinel2_valid_coverage_percent: float = Field(ge=0, le=100)
    sentinel2_mean_valid_observations_per_pixel: float = Field(ge=0)
    dynamic_world_observation_count: int | None = Field(default=None, ge=0)
    dynamic_world_first_observation_date: date | None = None
    dynamic_world_last_observation_date: date | None = None
    dynamic_world_mean_scene_cloud_cover_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    dynamic_world_valid_coverage_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    dynamic_world_mean_contributing_observations_per_valid_pixel: float | None = Field(
        default=None,
        ge=0,
    )


class ChangeEvidenceFactor(BaseModel):
    criterion: Literal[
        "data_availability",
        "observation_quality",
        "temporal_persistence",
        "indicator_agreement",
        "seasonal_comparability",
    ]
    met: bool
    explanation: str


class EvidenceAssessment(BaseModel):
    strength: Literal["insufficient evidence", "limited", "moderate", "strong"]
    factors: list[ChangeEvidenceFactor]
    interpretation: str


class AreaMeasurement(BaseModel):
    hectares: float = Field(ge=0)
    square_kilometres: float = Field(ge=0)


class VegetationChangeSummary(BaseModel):
    interpretation: Literal[
        "possible vegetation decline",
        "possible persistent vegetation loss",
        "insufficient evidence",
    ]
    mean_ndvi_change: float | None
    mean_tree_probability_change: float | None = Field(default=None, ge=-1, le=1)
    mean_vegetation_probability_change: float | None = Field(
        default=None,
        ge=-1,
        le=1,
    )
    possible_decline_area: AreaMeasurement | None
    persistent_loss_area: AreaMeasurement | None
    persistent_share_of_decline_area_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    ndvi_change_map: ChangeMapLayer | None
    possible_decline_map: ChangeMapLayer | None
    persistent_loss_map: ChangeMapLayer | None
    evidence: EvidenceAssessment
    warnings: list[str]


class UrbanChangeSummary(BaseModel):
    interpretation: Literal["potential built-up expansion", "insufficient evidence"]
    mean_ndbi_change: float | None
    mean_built_probability_change: float | None = Field(default=None, ge=-1, le=1)
    potential_expansion_area: AreaMeasurement | None
    persistent_expansion_area: AreaMeasurement | None
    persistent_share_of_expansion_area_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    ndbi_change_map: ChangeMapLayer | None
    built_probability_change_map: ChangeMapLayer | None
    expansion_map: ChangeMapLayer | None
    evidence: EvidenceAssessment
    warnings: list[str]


class TransitionArea(BaseModel):
    target_class_id: int = Field(ge=0, le=8)
    target_class_name: DynamicWorldClassName
    area: AreaMeasurement


class ImportantTransition(BaseModel):
    source_class_id: int = Field(ge=0, le=8)
    source_class_name: DynamicWorldClassName
    target_class_id: int = Field(ge=0, le=8)
    target_class_name: DynamicWorldClassName
    area: AreaMeasurement


class TransitionMatrixRow(BaseModel):
    source_class_id: int = Field(ge=0, le=8)
    source_class_name: DynamicWorldClassName
    transitions: list[TransitionArea] = Field(min_length=9, max_length=9)


class TransitionMatrix(BaseModel):
    source_dataset: Literal["GOOGLE/DYNAMICWORLD/V1"]
    area_basis: str
    paired_valid_area: AreaMeasurement
    rows: list[TransitionMatrixRow] = Field(min_length=9, max_length=9)


class EnvironmentalChangeResponse(BaseModel):
    status: Literal["available", "insufficient evidence"]
    data_sources: list[str]
    output_crs: str
    output_resolution_m: int = Field(gt=0)
    seasonal_windows_match: bool
    parameters: ChangeDetectionParameters
    baseline_quality: ChangePeriodQuality
    comparison_quality: ChangePeriodQuality
    vegetation: VegetationChangeSummary
    urban: UrbanChangeSummary
    transition_matrix: TransitionMatrix | None
    land_cover_conversion_interpretation: Literal[
        "possible land-cover conversion",
        "insufficient evidence",
    ]
    land_cover_conversion_area: AreaMeasurement | None
    possible_vegetation_or_bare_to_built_area: AreaMeasurement | None
    important_transitions: list[ImportantTransition]
    interpretation_note: str
    warnings: list[str]
