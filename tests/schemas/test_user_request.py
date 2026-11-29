# 회원가입 · 로그인 요청 스키마 검증 (휴대폰 번호 정규화 · 비밀번호 규칙)
import pytest
from pydantic import ValidationError

from app.schemas.user.user_request import (
    UserLoginRequest,
    UserSignUpRequest,
    normalize_phone_number,
)

VALID_PASSWORD = "pass!word1"


def signup(**overrides) -> UserSignUpRequest:
    data = {"name": "홍길동", "age": 34, "phone_number": "010-1234-5678", "password": VALID_PASSWORD}
    data.update(overrides)
    return UserSignUpRequest(**data)


#=== 휴대폰 번호 정규화 ===#
class TestNormalizePhoneNumber:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("01012345678", "01012345678"),
            ("010-1234-5678", "01012345678"),
            ("010 1234 5678", "01012345678"),
            (" 010.1234.5678 ", "01012345678"),
            ("011-123-4567", "0111234567"),   #10자리 구형 번호
            ("019-9999-0000", "01999990000"),
        ],
    )
    def test_valid_numbers_are_digits_only(self, raw: str, expected: str) -> None:
        assert normalize_phone_number(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "010-1234-567",      #010 은 11자리만 허용
            "011-123-456",       #9자리
            "010-1234-56789",    #12자리
            "012-1234-5678",     #없는 식별번호
            "02-1234-5678",      #유선 번호
            "abcdefghijk",
        ],
    )
    def test_invalid_numbers_raise(self, raw: str) -> None:
        with pytest.raises(ValueError):
            normalize_phone_number(raw)


#=== 회원가입 요청 ===#
class TestUserSignUpRequest:
    def test_phone_number_is_normalized(self) -> None:
        assert signup().phone_number == "01012345678"

    def test_name_is_stripped(self) -> None:
        assert signup(name="  홍길동  ").name == "홍길동"

    @pytest.mark.parametrize("name", ["", "   "])
    def test_blank_name_is_rejected(self, name: str) -> None:
        with pytest.raises(ValidationError):
            signup(name=name)

    def test_too_long_name_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            signup(name="가" * 51)

    def test_invalid_phone_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            signup(phone_number="02-123-4567")
        assert exc_info.value.errors()[0]["loc"] == ("phone_number",)

    @pytest.mark.parametrize(
        "password",
        [
            "ab!c12",      #8자 미만
            "password1",   #특수문자 없음
            "pass!word",   #숫자 없음
            "12345678!",   #영어 없음
        ],
    )
    def test_weak_password_is_rejected(self, password: str) -> None:
        with pytest.raises(ValidationError):
            signup(password=password)

    @pytest.mark.parametrize("age", [0, 121, -1])
    def test_invalid_age_is_rejected(self, age: int) -> None:
        with pytest.raises(ValidationError):
            signup(age=age)

    @pytest.mark.parametrize("field", ["name", "age", "phone_number", "password"])
    def test_required_fields(self, field: str) -> None:
        data = {"name": "홍길동", "age": 34, "phone_number": "01012345678", "password": VALID_PASSWORD}
        data.pop(field)
        with pytest.raises(ValidationError):
            UserSignUpRequest(**data)

    #이전 프론트가 보내던 email · user_name 은 더 이상 필요 없다 (보내도 무시)
    def test_legacy_fields_are_ignored(self) -> None:
        body = signup(email="old@example.com", user_name="olduser")
        assert not hasattr(body, "email")
        assert not hasattr(body, "user_name")


#=== 로그인 요청 ===#
class TestUserLoginRequest:
    def test_phone_number_keeps_digits_only(self) -> None:
        body = UserLoginRequest(phone_number="010-1234-5678", password="x")
        assert body.phone_number == "01012345678"

    #형식이 틀린 번호도 스키마에서는 통과시켜, 라우터가 401 로 응답하게 한다
    def test_malformed_phone_does_not_raise(self) -> None:
        body = UserLoginRequest(phone_number="02-123", password="x")
        assert body.phone_number == "02123"

    def test_empty_password_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            UserLoginRequest(phone_number="01012345678", password="")
