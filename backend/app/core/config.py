from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "TerraScope AI API"
    api_v1_prefix: str = "/api/v1"
    frontend_origin: str = "http://localhost:5173"
    ee_project_id: str | None = Field(default=None, validation_alias="EE_PROJECT_ID")
    max_aoi_area_square_km: float = Field(default=10_000, gt=0)
    analysis_database_path: Path = (
        PROJECT_ROOT / "backend" / "data" / "analyses.sqlite3"
    )
    object_storage_path: Path = PROJECT_ROOT / "backend" / "data" / "artifacts"
    aws_region: str = Field(default="ap-south-1", min_length=1)
    aws_s3_bucket: str = ""
    aws_dynamodb_table: str = ""
    aws_download_url_expires_seconds: int = Field(default=900, ge=60, le=604800)
    storage_backend: Literal["local", "s3"] = "local"
    analysis_repository: Literal["sqlite", "dynamodb"] = "sqlite"
    dynamic_world_study_longitude: float = Field(
        default=78.4867,
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )
    dynamic_world_study_latitude: float = Field(
        default=17.3850,
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    dynamic_world_buffer_radius_m: float = Field(
        default=5_000,
        gt=0,
        allow_inf_nan=False,
    )
    dynamic_world_baseline_start_date: date = date(2024, 11, 1)
    dynamic_world_baseline_end_date: date = date(2024, 12, 1)
    dynamic_world_comparison_start_date: date = date(2025, 11, 1)
    dynamic_world_comparison_end_date: date = date(2025, 12, 1)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
