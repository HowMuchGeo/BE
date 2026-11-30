from typing import List, Literal, Optional
from pydantic import BaseModel, Field

#단지 필지 (계산 화면으로 그대로 넘어간다 — /zone 의 parcels 와 같은 형태)
class ApartmentParcel(BaseModel):
    pnu: str
    area_m2: float = Field(..., description="필지 면적(㎡). 지적도 폴리곤에서 계산")
    land_price_per_m2: float = Field(..., description="개별공시지가 (원/㎡)")

#재건축 대상 아파트 단지
class ApartmentComplexItem(BaseModel):
    id: str = Field(..., description="단지 대표 필지 PNU")
    name: str = Field(..., description="단지 이름. 건축물대장에 없으면 지번 주소")
    address: str = Field(..., description="대표 필지 지번 주소")
    relation: Literal["self", "adjacent", "across_road"] = Field(
        ..., description="self : 사용자 주소의 단지 / adjacent : 붙어 있는 단지 / across_road : 도로 하나를 두고 마주 보는 단지"
    )
    household_count: Optional[int] = Field(None, description="세대수 (건축물대장 총괄표제부)")
    approval_year: Optional[int] = Field(None, description="사용승인 연도")
    confirmed: bool = Field(True, description="건축물대장에서 아파트로 확인했는지. false 면 사용자 주소의 필지를 그대로 돌려준 것이다 (self 만 해당)")
    parcels: List[ApartmentParcel]

class AdjacentApartmentsResponse(BaseModel):
    apartments: List[ApartmentComplexItem] = Field(..., description="사용자 주소의 단지가 맨 앞. 아파트를 못 찾으면 빈 목록")
    unchecked_count: int = Field(0, description="건축물대장 조회에 실패해 아파트인지 확인하지 못한 후보 필지 수. 0 보다 크면 목록이 빠졌을 수 있다")
