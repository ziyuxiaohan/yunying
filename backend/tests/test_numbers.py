from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import BusinessError
from app.domains.common import decimal, product, sum_money
from app.domains.ledger import validate_dates
from app.jobs.maintenance import six_months_before


def test_large_money_validation_and_balance_never_use_default_decimal_precision():
    large = decimal("1234567890123456789012345678901234567890.12", 2)
    assert sum_money(large, Decimal("0.01"), Decimal("-1.00")) == Decimal("1234567890123456789012345678901234567889.13")
    assert product(Decimal("12345678901234567890.1234"), Decimal("1.2345")) == Decimal("15240740603574074060.35733730")


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1.234"])
def test_invalid_money_is_rejected(value):
    with pytest.raises(BusinessError):
        decimal(value, 2)


def test_dates_and_calendar_retention():
    validate_dates(date(2026, 12, 8), date(2026, 1, 1), date(2026, 12, 8), date(2026, 12, 8))
    with pytest.raises(BusinessError):
        validate_dates(date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 8), date(2026, 12, 8))
    assert six_months_before(date(2026, 8, 31)) == date(2026, 2, 28)
