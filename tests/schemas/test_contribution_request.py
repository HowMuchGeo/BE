# 분담금 계산 요청 스키마 : 계산 화면에서 새로 보내는 값 검증
import pytest
from pydantic import ValidationError

from app.schemas.realestate.realestate_request import ContributionRequest

BASE = {
    "credit_token": "t" * 32,
    "site_area_m2": 10_000,
    "member_count": 100,
    "far_base": 250,
    "sliders": {"floor_area_ratio": 250},
    "owner": {},
}


def request(**overrides) -> ContributionRequest:
    return ContributionRequest(**{**BASE, **overrides})


class TestMemberPriceTargetRate:
    def test_default_is_none(self) -> None:
        #없으면 라우터가 기본 100% 를 쓴다
        assert request().member_price_target_rate is None

    @pytest.mark.parametrize("rate", [50, 100, 120.5, 200])
    def test_accepts_range(self, rate: float) -> None:
        assert request(member_price_target_rate=rate).member_price_target_rate == rate

    @pytest.mark.parametrize("rate", [49.9, 0, 200.1, 500])
    def test_rejects_out_of_range(self, rate: float) -> None:
        with pytest.raises(ValidationError):
            request(member_price_target_rate=rate)


class TestRentalBasis:
    @pytest.mark.parametrize("basis", ["area", "households"])
    def test_accepts(self, basis: str) -> None:
        assert request(rental_basis=basis).rental_basis == basis

    def test_rejects_unknown(self) -> None:
        with pytest.raises(ValidationError):
            request(rental_basis="units")
