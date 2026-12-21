from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete

from app.core import validators as v
from app.core.errors import AppError
from app.core.fy import financial_year, format_number
from app.core.money import back_out_taxable, spread, split_tax
from app.db import tx
from app.tables import number_series
from tests.helpers import loc, purchase, variant


def test_financial_year_rolls_on_1_april():
    assert financial_year(date(2027, 3, 31)) == "2026-27"
    assert financial_year(date(2027, 4, 1)) == "2027-28"
    assert format_number("INV-2026-27-", 1) == "INV-2026-27-0001"


def test_money_rounding():
    assert back_out_taxable(105000, Decimal("5")) == 100000
    assert split_tax(51, True) == (26, 25, 0) and split_tax(51, False) == (0, 0, 51)
    assert sum(spread(100, [1, 1, 1])) == 100
    assert sum(spread(1001, [3, 7, 11])) == 1001


def test_validators():
    assert v.gstin("32abcde1234f1z5") == "32ABCDE1234F1Z5"
    for bad in ("32ABCDE1234F1Y5", "99ABCDE1234F1Z5", "32ABCDE1234F1Z"):
        with pytest.raises(AppError):
            v.gstin(bad)
    assert v.phone("098765 43210") == "+919876543210"
    assert v.phone("919876543210") == "+919876543210"
    with pytest.raises(AppError):
        v.hsn("12345")
    assert v.quantity("2.5", whole=False) == Decimal("2.500")
    for bad in ("2.5555", "-1", "0", "abc"):
        with pytest.raises(AppError):
            v.quantity(bad, whole=False)
    assert v.find_sensitive({"sku": "KUR-4111-1111-1111-1111", "id": "123e4567-e89b-12d3-a456-426614174000"}) is None
    assert v.find_sensitive({"notes": "card 4111111111111111"}) == "notes"


def test_missing_series_is_reported(owner):
    vv = variant(owner)
    purchase(owner, [(vv["id"], 1, 100)])
    with tx() as conn:
        conn.execute(delete(number_series).where(number_series.c.series_code == "INV"))
    r = owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash",
                                 "lines": [{"variant_id": vv["id"], "qty": "1"}]}, idem=True)
    assert r.status_code == 500 and r.json()["error"]["code"] == "number_series_missing"
    from app.jobs.tasks import ensure_number_series
    ensure_number_series()
    assert owner.post("/invoices", {"location_id": loc(owner), "payment_type": "cash",
                                    "lines": [{"variant_id": vv["id"], "qty": "1"}]}, idem=True).status_code == 201
