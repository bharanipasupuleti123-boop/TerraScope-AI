from colorsys import hsv_to_rgb
from math import asin, atan2, cos, pi, radians, sin
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.core.config import get_settings
from app.schemas.analysis import (
    DynamicWorldQualityOptions,
    GeoJSONPolygon,
    ObservationPeriod,
    Position,
    EARTH_MEAN_RADIUS_METERS,
)
from app.schemas.change_detection import AreaMeasurement
from app.schemas.land_cover import (
    DYNAMIC_WORLD_CLASS_NAMES,
    DynamicWorldClassName,
    DynamicWorldPeriodSummary,
    LandCoverMapLayer,
)

CLASS_NAMES = DYNAMIC_WORLD_CLASS_NAMES

TransitionPriority = Literal[
    "trees_to_built",
    "trees_to_bare_ground",
    "grass_to_built",
    "crops_to_built",
    "vegetation_to_bare_ground",
    "bare_ground_to_vegetation",
    "built_area_to_vegetation",
]

_BUFFER_VERTEX_COUNT = 128


def _configured_period(start_name: str, end_name: str) -> ObservationPeriod:
    settings = get_settings()
    return ObservationPeriod(
        start_date=getattr(settings, start_name),
        end_date=getattr(settings, end_name),
    )


def _geodesic_buffer_polygon(
    center: Position,
    radius_m: float,
) -> GeoJSONPolygon:
    longitude, latitude = map(radians, center)
    angular_distance = radius_m / EARTH_MEAN_RADIUS_METERS
    ring: list[list[float]] = []
    for index in range(_BUFFER_VERTEX_COUNT):
        bearing = 2 * pi * index / _BUFFER_VERTEX_COUNT
        point_latitude = asin(
            sin(latitude) * cos(angular_distance)
            + cos(latitude) * sin(angular_distance) * cos(bearing)
        )
        point_longitude = longitude + atan2(
            sin(bearing) * sin(angular_distance) * cos(latitude),
            cos(angular_distance) - sin(latitude) * sin(point_latitude),
        )
        ring.append(
            [
                (point_longitude * 180 / pi + 540) % 360 - 180,
                point_latitude * 180 / pi,
            ]
        )
    ring.append(ring[0])
    return GeoJSONPolygon.model_validate(
        {"type": "Polygon", "coordinates": [ring]}
    )


class DynamicWorldTransitionRequest(BaseModel):
    area_of_interest: GeoJSONPolygon | None = None
    center: Position | None = None
    buffer_radius_m: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    baseline_period: ObservationPeriod = Field(
        default_factory=lambda: _configured_period(
            "dynamic_world_baseline_start_date",
            "dynamic_world_baseline_end_date",
        )
    )
    comparison_period: ObservationPeriod = Field(
        default_factory=lambda: _configured_period(
            "dynamic_world_comparison_start_date",
            "dynamic_world_comparison_end_date",
        )
    )
    dynamic_world_quality: DynamicWorldQualityOptions = Field(
        default_factory=DynamicWorldQualityOptions
    )

    @model_validator(mode="after")
    def validate_study_region_and_periods(
        self,
    ) -> "DynamicWorldTransitionRequest":
        if self.baseline_period.end_date >= self.comparison_period.start_date:
            raise ValueError(
                "baseline_period must end before comparison_period starts."
            )
        if self.area_of_interest is not None:
            if self.center is not None or self.buffer_radius_m is not None:
                raise ValueError(
                    "Provide either area_of_interest or center and buffer_radius_m, not both."
                )
            return self

        settings = get_settings()
        if self.center is None:
            self.center = (
                settings.dynamic_world_study_longitude,
                settings.dynamic_world_study_latitude,
            )
        if self.buffer_radius_m is None:
            self.buffer_radius_m = settings.dynamic_world_buffer_radius_m
        _geodesic_buffer_polygon(self.center, self.buffer_radius_m)
        return self

    def resolved_area_of_interest(self) -> GeoJSONPolygon:
        if self.area_of_interest is not None:
            return self.area_of_interest
        if self.center is None or self.buffer_radius_m is None:
            raise ValueError("A valid study region is required.")
        return _geodesic_buffer_polygon(self.center, self.buffer_radius_m)

    def study_region(self) -> "DynamicWorldStudyRegion":
        return DynamicWorldStudyRegion(
            area_of_interest=self.resolved_area_of_interest(),
            center=self.center,
            buffer_radius_m=self.buffer_radius_m,
        )


class DynamicWorldStudyRegion(BaseModel):
    area_of_interest: GeoJSONPolygon
    center: Position | None
    buffer_radius_m: float | None = Field(default=None, gt=0)


class DynamicWorldTransitionAreaSummary(BaseModel):
    study_region_area: AreaMeasurement
    baseline_valid_area: AreaMeasurement | None
    comparison_valid_area: AreaMeasurement | None
    common_valid_area: AreaMeasurement
    transition_matrix_area: AreaMeasurement | None
    common_valid_coverage_percent: float = Field(ge=0, le=100)


class LandCoverTransition(BaseModel):
    transition_code: int = Field(ge=0, le=80)
    baseline_class_id: int = Field(ge=0, le=8)
    baseline_class: DynamicWorldClassName
    comparison_class_id: int = Field(ge=0, le=8)
    comparison_class: DynamicWorldClassName
    transition_name: str
    area: AreaMeasurement
    percentage_of_common_valid_area: float = Field(ge=0, le=100)
    priority_categories: list[TransitionPriority]

    @model_validator(mode="after")
    def validate_code_and_names(self) -> "LandCoverTransition":
        if self.transition_code != self.baseline_class_id * 9 + self.comparison_class_id:
            raise ValueError("transition_code does not match the class pair.")
        if self.baseline_class != CLASS_NAMES[self.baseline_class_id]:
            raise ValueError("baseline_class does not match baseline_class_id.")
        if self.comparison_class != CLASS_NAMES[self.comparison_class_id]:
            raise ValueError("comparison_class does not match comparison_class_id.")
        expected_name = f"{self.baseline_class} to {self.comparison_class}"
        if self.transition_name != expected_name:
            raise ValueError("transition_name does not match the class pair.")
        return self


class LandCoverTransitionMatrixRow(BaseModel):
    baseline_class_id: int = Field(ge=0, le=8)
    baseline_class: DynamicWorldClassName
    cells: list[LandCoverTransition] = Field(min_length=9, max_length=9)


class DynamicWorldTransitionResponse(BaseModel):
    dataset: Literal["GOOGLE/DYNAMICWORLD/V1"]
    output_crs: str
    output_resolution_m: int = Field(gt=0)
    class_order: list[DynamicWorldClassName] = Field(min_length=9, max_length=9)
    probability_bands: list[str] = Field(min_length=9, max_length=9)
    study_region: DynamicWorldStudyRegion
    available: bool
    baseline: DynamicWorldPeriodSummary | None
    comparison: DynamicWorldPeriodSummary | None
    areas: DynamicWorldTransitionAreaSummary
    transition_matrix: list[LandCoverTransitionMatrixRow] = Field(
        default_factory=list,
        max_length=9,
    )
    ranked_transitions: list[LandCoverTransition] = Field(default_factory=list)
    priority_transitions: list[LandCoverTransition] = Field(default_factory=list)
    baseline_classification_map_layer: LandCoverMapLayer | None
    comparison_classification_map_layer: LandCoverMapLayer | None
    transition_map_layer: LandCoverMapLayer | None
    interpretation_note: str
    warnings: list[str]


def transition_map_palette() -> list[str]:
    palette: list[str] = []
    for code in range(81):
        red, green, blue = hsv_to_rgb(code / 81, 0.66, 0.86)
        palette.append(
            f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"
        )
    return palette
