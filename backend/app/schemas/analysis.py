from datetime import date
from math import pi, sin
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator
from shapely.geometry import Polygon
from shapely.validation import explain_validity

from app.core.config import get_settings
from app.schemas.change_detection import ChangeDetectionParameters

Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Position = tuple[Longitude, Latitude]
EARTH_MEAN_RADIUS_METERS = 6_371_008.8


def _ring_area_square_metres(ring: list[Position]) -> float:
    longitude_latitude = [(lon * pi / 180, lat * pi / 180) for lon, lat in ring]
    area_sum = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(
        longitude_latitude,
        longitude_latitude[1:],
    ):
        longitude_delta = (lon2 - lon1 + pi) % (2 * pi) - pi
        area_sum += longitude_delta * (sin(lat1) + sin(lat2))
    return abs(area_sum) * EARTH_MEAN_RADIUS_METERS**2 / 2


def estimate_polygon_area_square_kilometres(
    coordinates: list[list[Position]],
) -> float:
    return max(
        0.0,
        _ring_area_square_metres(coordinates[0])
        - sum(_ring_area_square_metres(ring) for ring in coordinates[1:]),
    ) / 1_000_000


class GeoJSONPolygon(BaseModel):
    type: Literal["Polygon"]
    coordinates: list[list[Position]] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_polygon(self) -> "GeoJSONPolygon":
        for ring in self.coordinates:
            if len(ring) < 4:
                raise ValueError("Polygon rings must contain at least four positions.")
            if ring[0] != ring[-1]:
                raise ValueError("Polygon rings must be closed.")
            if len(set(ring[:-1])) < 3:
                raise ValueError("Polygon rings must contain at least three distinct positions.")

        polygon = Polygon(shell=self.coordinates[0], holes=self.coordinates[1:])
        if not polygon.is_valid:
            raise ValueError(
                f"Area of interest is not a valid polygon: {explain_validity(polygon)}"
            )
        if polygon.is_empty or polygon.area == 0:
            raise ValueError("Area of interest must have a non-zero area.")
        area_square_kilometres = estimate_polygon_area_square_kilometres(
            self.coordinates
        )
        maximum_area = get_settings().max_aoi_area_square_km
        if area_square_kilometres > maximum_area:
            raise ValueError(
                f"Area of interest exceeds the {maximum_area:g} km² limit."
            )
        return self


class ObservationPeriod(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_date_order(self) -> "ObservationPeriod":
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date.")
        if self.end_date > date.today():
            raise ValueError("Observation periods cannot end in the future.")
        return self


class EnvironmentalIndexThresholds(BaseModel):
    ndvi: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)
    ndbi: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)
    ndmi: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)


class DynamicWorldQualityOptions(BaseModel):
    max_scene_cloud_cover_percent: float = Field(
        default=35,
        ge=0,
        le=100,
        allow_inf_nan=False,
    )
    minimum_top1_probability: float = Field(
        default=0.5,
        ge=0,
        le=1,
        allow_inf_nan=False,
    )


class SatelliteRetrievalRequest(BaseModel):
    area_of_interest: GeoJSONPolygon
    baseline_period: ObservationPeriod
    comparison_period: ObservationPeriod
    thresholds: EnvironmentalIndexThresholds = Field(
        default_factory=EnvironmentalIndexThresholds
    )
    dynamic_world_quality: DynamicWorldQualityOptions = Field(
        default_factory=DynamicWorldQualityOptions
    )
    change_detection: ChangeDetectionParameters = Field(
        default_factory=ChangeDetectionParameters
    )

    @model_validator(mode="after")
    def validate_period_order(self) -> "SatelliteRetrievalRequest":
        if self.baseline_period.end_date >= self.comparison_period.start_date:
            raise ValueError(
                "baseline_period must end before comparison_period starts."
            )
        return self
