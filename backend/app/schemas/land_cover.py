from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.indices import PeriodName

DynamicWorldClassName = Literal[
    "Water",
    "Trees",
    "Grass",
    "Flooded vegetation",
    "Crops",
    "Shrub and scrub",
    "Built area",
    "Bare ground",
    "Snow and ice",
]
DYNAMIC_WORLD_CLASS_NAMES = (
    "Water",
    "Trees",
    "Grass",
    "Flooded vegetation",
    "Crops",
    "Shrub and scrub",
    "Built area",
    "Bare ground",
    "Snow and ice",
)


class LandCoverMapLayer(BaseModel):
    tile_url_template: str
    min_zoom: int = 0
    max_zoom: int = 18
    visualization_min: float
    visualization_max: float
    palette: list[str]
    attribution: str


class DynamicWorldClassSummary(BaseModel):
    class_id: int = Field(ge=0, le=8)
    class_name: DynamicWorldClassName
    mean_probability: float = Field(ge=0, le=1)
    probability_weighted_area_hectares: float = Field(ge=0)
    probability_weighted_area_percent: float = Field(ge=0, le=100)


class DynamicWorldPeriodSummary(BaseModel):
    period: PeriodName
    start_date: date
    end_date: date
    candidate_observation_count: int = Field(ge=1)
    first_observation_date: date | None
    last_observation_date: date | None
    mean_source_cloud_cover_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    valid_coverage_percent: float = Field(ge=0, le=100)
    mean_contributing_observations_per_valid_pixel: float = Field(ge=0)
    mean_top_class_probability: float = Field(ge=0, le=1)
    valid_area_hectares: float = Field(ge=0)
    classes: list[DynamicWorldClassSummary] = Field(min_length=9, max_length=9)
    label_map_layer: LandCoverMapLayer
    probability_map_layer: LandCoverMapLayer
    warnings: list[str]


class PossibleLandCoverTransition(BaseModel):
    source_class_id: int = Field(ge=1, le=5)
    source_class_name: DynamicWorldClassName
    target_class_id: Literal[6] = 6
    target_class_name: Literal["Built area"] = "Built area"
    modal_label_area_hectares: float = Field(ge=0)


class DynamicWorldComparisonResponse(BaseModel):
    dataset: Literal["GOOGLE/DYNAMICWORLD/V1"]
    output_crs: str
    output_resolution_m: int = Field(gt=0)
    available: bool
    probability_bands: list[str] = Field(min_length=9, max_length=9)
    max_scene_cloud_cover_percent: float = Field(ge=0, le=100)
    minimum_top1_probability: float = Field(ge=0, le=1)
    minimum_image_count_warning_threshold: int = Field(ge=1)
    low_coverage_warning_threshold_percent: float = Field(ge=0, le=100)
    probability_interpretation_note: str
    transition_interpretation_note: str
    baseline: DynamicWorldPeriodSummary | None
    comparison: DynamicWorldPeriodSummary | None
    possible_vegetation_to_built_transitions: list[PossibleLandCoverTransition]
    warnings: list[str]
