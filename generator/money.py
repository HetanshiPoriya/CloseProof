"""Money helpers.

Money is always an integer number of paise. Floats are never used for
money anywhere in CloseProof. Percentages arrive as decimal strings and
are handled with `decimal.Decimal`, which is exact for base-10 input.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

HUNDRED = Decimal(100)


def pct_of_paise(amount_paise: int, pct: str | Decimal) -> int:
    """`pct` percent of `amount_paise`, rounded half up to whole paise."""
    if not isinstance(amount_paise, int):
        raise TypeError(f"amount_paise must be int, got {type(amount_paise)!r}")
    raw = (Decimal(amount_paise) * Decimal(str(pct))) / HUNDRED
    return int(raw.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def rupees(paise: int) -> str:
    """Format paise for humans: 4882000 -> '48,820.00'."""
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(int(paise)), 100)
    return f"{sign}{whole:,}.{frac:02d}"


def paise_csv(paise: int) -> str:
    """CSV cell for a paise amount: always a bare integer, never a float."""
    if not isinstance(paise, int):
        raise TypeError(f"money must be int paise, got {paise!r}")
    return str(paise)
