from typing import Literal
from pydantic import BaseModel, Field, field_validator
from app.schemas.organization_scenario import OrganizationScenarioRequest

ProjectType = Literal["재개발", "재건축"]

#이름 앞뒤 공백 제거 + 빈 값 거절
def normalize_analysis_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise ValueError("분석 이름을 입력해 주세요.")
    return normalized

#내 폴더 분석 저장 요청 스키마
class SavedAnalysisCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    project_type: ProjectType | None = None
    address: str | None = Field(None, max_length=200)
    scenario: OrganizationScenarioRequest

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return normalize_analysis_name(value)

    @field_validator("address")
    @classmethod
    def normalize_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split()) or None

#내 폴더 분석 이름 변경 요청 스키마
class SavedAnalysisUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return normalize_analysis_name(value)
