from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

IndexName = Literal["NDVI", "NDBI", "NDMI"]
PeriodName = Literal["baseline", "comparison"]


class IndexMapLayer(BaseModel):
    tile_url_template: str
    min_zoom: int = 0
    max_zoom: int = 18
    visualization_min: float
    visualization_max: float
    palette: list[str]
    attribution: str


class IndexStatistics(BaseModel):
    mean: float | None
    median: float | None
    minimum: float | None
    maximum: float | None
    valid_pixel_count: int = Field(ge=0)


class IndexThresholdMeasurement(BaseModel):
    threshold: float
    share_above_threshold_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )
    purpose: str


class IndexPeriodResult(BaseModel):
    period: PeriodName
    start_date: date
    end_date: date
    window_midpoint_date: date
    statistics: IndexStatistics
    map_layer: IndexMapLayer
    threshold_measurement: IndexThresholdMeasurement | None
    warnings: list[str]


class IndexTrendPoint(BaseModel):
    period: PeriodName
    window_midpoint_date: date
    mean_value: float | None
    valid_pixel_count: int = Field(ge=0)


class EnvironmentalIndexComparison(BaseModel):
    name: IndexName
    formula: str
    units: Literal["unitless"]
    visualization_min: float
    visualization_max: float
    palette: list[str]
    configured_threshold: float | None
    baseline: IndexPeriodResult
    comparison: IndexPeriodResult
    trend_points: list[IndexTrendPoint]
