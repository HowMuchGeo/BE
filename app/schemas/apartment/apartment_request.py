from pydantic import BaseModel, Field

#주소지 인접 아파트 목록 요청 스키마 (재건축 페이지)
class AdjacentApartmentsRequest(BaseModel):
    latitude: float = Field(..., ge=33.0, le=39.0, description="사용자 주소의 위도 (/location 응답)")
    longitude: float = Field(..., ge=124.0, le=132.0, description="사용자 주소의 경도 (/location 응답)")
    address: str = Field("", max_length=200, description="사용자가 입력한 주소 (기록용)")
