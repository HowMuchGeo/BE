import re
from pydantic import BaseModel, Field, field_validator

#휴대폰 번호 : 010 은 11자리, 구형 011/016/017/018/019 는 10~11자리
PHONE_NUMBER_PATTERN = re.compile(r"^(?:010\d{8}|01[16789]\d{7,8})$")
PASSWORD_SPECIAL_CHAR_PATTERN = re.compile(r"[!@#$%^&*(),.?\":{}|<>_\-+=~`'\[\]\\/;]")
PASSWORD_LETTER_PATTERN = re.compile(r"[A-Za-z]")
PASSWORD_DIGIT_PATTERN = re.compile(r"\d")
PASSWORD_MIN_LENGTH = 8
PASSWORD_RULE_MESSAGE = "8자 이상, 영어, 숫자, 특수문자 3개 조합 필수"

#휴대폰 번호 정규화 : 하이픈·공백 등을 제거하고 숫자만 남긴 뒤 형식 검증
def normalize_phone_number(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if not PHONE_NUMBER_PATTERN.fullmatch(digits):
        raise ValueError("올바른 휴대폰 번호 형식이 아닙니다. (예: 010-1234-5678)")
    return digits

#비밀번호 규칙 (기능명세) : 8자 이상 + 영어 · 숫자 · 특수문자 모두 포함
def validate_password_rule(value: str) -> str:
    if (
        len(value) < PASSWORD_MIN_LENGTH
        or not PASSWORD_LETTER_PATTERN.search(value)
        or not PASSWORD_DIGIT_PATTERN.search(value)
        or not PASSWORD_SPECIAL_CHAR_PATTERN.search(value)
    ):
        raise ValueError(PASSWORD_RULE_MESSAGE)
    return value

#이름 규칙 : 앞뒤 공백 제거, 빈 값 거절
def validate_name_rule(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("이름을 입력해 주세요.")
    return value

#회원가입 요청 스키마
#모든 사용자는 개인 계정으로 가입하고, 이후 크레딧 결제 또는 조합 플랜 결제를 선택한다
class UserSignUpRequest(BaseModel):

    name: str = Field(..., min_length=1, max_length=50, description="이름")
    age: int = Field(..., ge=1, le=120, description="나이")
    phone_number: str = Field(..., description="휴대폰 번호 (하이픈 허용)")
    password: str = Field(..., min_length=PASSWORD_MIN_LENGTH, max_length=128, description="비밀번호 (8자 이상, 영어 · 숫자 · 특수문자)")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_name_rule(value)

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value: str) -> str:
        return normalize_phone_number(value)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_rule(value)

#로그인 요청 스키마
class UserLoginRequest(BaseModel):

    phone_number: str = Field(..., description="휴대폰 번호 (하이픈 허용)")
    password: str = Field(..., min_length=1, max_length=128, description="비밀번호")

    #형식이 틀린 번호도 422 대신 401 로 응답하도록 숫자만 남긴다 (계정 존재 여부 노출 방지)
    @field_validator("phone_number")
    @classmethod
    def strip_phone_number(cls, value: str) -> str:
        return re.sub(r"\D", "", value or "")

#이름 변경 요청 스키마
class UserProfileUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=50, description="이름")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return validate_name_rule(value)

#비밀번호 변경 요청 스키마
class UserPasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128, description="현재 비밀번호")
    new_password: str = Field(..., min_length=PASSWORD_MIN_LENGTH, max_length=128, description="새 비밀번호 (8자 이상, 영어 · 숫자 · 특수문자)")

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password_rule(value)

#조직 가입 요청 스키마
class JoinOrganizationRequest(BaseModel):
    invitation_code: str = Field(..., min_length=4, max_length=32)
