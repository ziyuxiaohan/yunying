from decimal import Decimal

from app.domains.pricing import calculate


def test_quantity_and_unit_price_keep_full_decimal_product():
    result = calculate(Decimal("0.1234"), Decimal("1.2345"), "Confirmed", [])

    assert result["unit_price"] == Decimal("1.2345")
    assert result["amount"] == Decimal("0.15233730")
    assert result["price_source"] == "聚水潭接口"
    assert result["price_status"] == "已确认"
    assert result["counts_for_valuation"] is True


def test_zero_api_price_remains_pending_without_zero_valuation():
    result = calculate(Decimal("3"), Decimal("0"), "Confirmed", [])

    assert result == {
        "unit_price": None,
        "amount": None,
        "price_source": None,
        "price_status": "待确认",
        "counts_for_valuation": False,
    }


def test_nonconfirmed_source_does_not_count_even_when_price_is_known():
    result = calculate(Decimal("-2.5"), Decimal("4.1250"), "WaitConfirm", [])

    assert result["amount"] == Decimal("-10.31250")
    assert result["counts_for_valuation"] is False
