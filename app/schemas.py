from pydantic import BaseModel, Field


class Point(BaseModel):
    lng: float = Field(..., ge=-180.0, le=180.0, description="经度")
    lat: float = Field(..., ge=-90.0, le=90.0, description="纬度")


class FenceCreate(BaseModel):
    fence_id: str = Field(..., min_length=1, description="围栏ID")
    polygon: list[Point] = Field(..., min_length=3, description="多边形顶点（经度,纬度）")


class FenceResponse(BaseModel):
    fence_id: str
    geohashes: list[str]


class BikeLocationReport(BaseModel):
    bike_no: str = Field(..., min_length=1, description="单车编号")
    lng: float
    lat: float


class BikeLocationResponse(BaseModel):
    bike_no: str
    lng: float
    lat: float
    in_fence: bool
    message: str
    violation_count: int
