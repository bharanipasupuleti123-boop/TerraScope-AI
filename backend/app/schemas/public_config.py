from pydantic import BaseModel, Field


class PublicConfigResponse(BaseModel):
    max_aoi_area_square_km: float = Field(gt=0)
