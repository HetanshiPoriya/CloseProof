"""The leak library: one module per reason code.

The order is fixed, so two runs of the same batch produce the same
candidates in the same order.
"""

from __future__ import annotations

from . import (
    adjustment,
    capture_differs_from_order,
    cross_period_refund,
    dispute_lost_debit,
    fee_on_refund,
    holiday_delay,
    narration_garbled,
    on_hold_deferred,
    orphan_payment,
    partial_refund,
    rounding,
)

# Leaks that move money, and so take part in the gap arithmetic.
GAP_LEAKS = (
    fee_on_refund,
    partial_refund,
    cross_period_refund,
    dispute_lost_debit,
    adjustment,
    orphan_payment,
    capture_differs_from_order,
)

# Explanations that move no money: a late date, an unreadable
# description, a payment released from an earlier hold.
FINDING_LEAKS = (
    on_hold_deferred,
    holiday_delay,
    narration_garbled,
)

LEAK_CODES = tuple(module.code for module in GAP_LEAKS) + (rounding.code,)
FINDING_CODES = tuple(module.code for module in FINDING_LEAKS)

__all__ = [
    "GAP_LEAKS",
    "FINDING_LEAKS",
    "LEAK_CODES",
    "FINDING_CODES",
    "rounding",
]
