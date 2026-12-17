from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.change_detection import EnvironmentalChangeResponse
from app.schemas.indices import EnvironmentalIndexComparison
from app.schemas.land_cover import DynamicWorldComparisonResponse


class SatelliteMapLayer(BaseModel):
    tile_url_template: str
    min_zoom: int = 0
    max_zoom: int = 18
    attribution: str


class ObservationMetadata(BaseModel):
    start_date: date
    end_date: date
    available_image_count: int = Field(ge=1)
    first_observation_date: date | None
    last_observation_date: date | None
    mean_scene_cloud_cover_percent: float | None = Field(default=None, ge=0, le=100)
    valid_coverage_percent: float = Field(ge=0, le=100)
    mean_valid_observations_per_pixel: float = Field(ge=0)
    map_layer: SatelliteMapLayer
    warnings: list[str]


class SatelliteComparisonResponse(BaseModel):
    dataset: Literal["COPERNICUS/S2_SR_HARMONIZED"]
    composite_method: Literal["median"]
    composite_bands: list[str]
    native_band_resolutions_m: dict[str, int]
    cloud_mask_method: str
    masked_scl_classes: list[int]
    output_crs: str
    output_resolution_m: int
    seasonal_windows_match: bool
    minimum_image_count_warning_threshold: int
    low_coverage_warning_threshold_percent: float
    warnings: list[str]
    baseline: ObservationMetadata
    comparison: ObservationMetadata
    indexes: list[EnvironmentalIndexComparison] | None
    dynamic_world: DynamicWorldComparisonResponse | None
    change_detection: EnvironmentalChangeResponse | None
