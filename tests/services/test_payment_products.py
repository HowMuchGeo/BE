# 결제 상품 : 크레딧 5 ~ 30회 (5회 단위, 1회 ₩100) · 조합 플랜
import pytest

from app.services.payment_service import CREDIT_AMOUNTS, get_product, list_products


@pytest.mark.parametrize("amount", [5, 10, 15, 20, 25, 30])
def test_credit_products(amount: int) -> None:
    product = get_product(f"CREDIT_{amount}")

    assert product is not None
    assert product.type == "credit"
    assert product.credit_amount == amount
    assert product.price == amount * 100


def test_credit_code_is_case_insensitive() -> None:
    assert get_product("credit_10").code == "CREDIT_10"


@pytest.mark.parametrize("code", ["CREDIT_0", "CREDIT_7", "CREDIT_35", "UNKNOWN"])
def test_unknown_products(code: str) -> None:
    assert get_product(code) is None


@pytest.mark.parametrize(("code", "price"), [("Standard", 10_000), ("Pro", 50_000), ("Premium", 100_000)])
def test_plan_products(code: str, price: int) -> None:
    product = get_product(code)
    assert product.type == "plan"
    assert product.price == price


def test_list_products_has_all() -> None:
    codes = {product.code for product in list_products()}
    assert {f"CREDIT_{amount}" for amount in CREDIT_AMOUNTS} | {"Standard", "Pro", "Premium"} <= codes
