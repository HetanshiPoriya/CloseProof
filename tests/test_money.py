"""Money is integer paise, rounded half up, and never a float."""

from __future__ import annotations

import pytest

from generator.money import paise_csv, pct_of_paise, rupees


@pytest.mark.parametrize(
    "amount,pct,expected",
    [
        (1000000, "2.00", 20000),      # 2% of INR 10,000 is INR 200
        (20000, "18.00", 3600),        # GST on a INR 200 fee
        (1, "50.00", 1),               # half a paisa rounds up, not down
        (3, "50.00", 2),               # 1.5 paise rounds to 2
        (150000, "0.40", 600),
        (99999, "1.90", 1900),         # 1899.981 rounds to 1900
        (0, "2.00", 0),
    ],
)
def test_pct_of_paise_rounds_half_up(amount, pct, expected):
    assert pct_of_paise(amount, pct) == expected


def test_pct_of_paise_rejects_floats():
    with pytest.raises(TypeError):
        pct_of_paise(1000.5, "2.00")


def test_paise_csv_rejects_floats():
    with pytest.raises(TypeError):
        paise_csv(1234.0)


def test_rupees_formats_for_humans():
    assert rupees(4882000) == "48,820.00"
    assert rupees(1) == "0.01"
    assert rupees(-118000) == "-1,180.00"
