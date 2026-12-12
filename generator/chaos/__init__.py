"""The leak library: one module per reason code.

The registry order is fixed, so planting is reproducible.
"""

from __future__ import annotations

from .adjustment import Adjustment
from .base import Chaos
from .capture_differs_from_order import CaptureDiffersFromOrder
from .cross_period_refund import CrossPeriodRefund
from .dispute_lost_debit import DisputeLostDebit
from .duplicate_order import DuplicateOrder
from .fee_on_refund import FeeOnRefund
from .fee_rate_mismatch import FeeRateMismatch
from .gst_on_exempt_card import GstOnExemptCard
from .holiday_delay import HolidayDelay
from .narration_garbled import NarrationGarbled
from .on_hold_deferred import OnHoldDeferred
from .orphan_payment import OrphanPayment
from .partial_refund import PartialRefund
from .rounding import Rounding

CHAOS_CLASSES: tuple[type[Chaos], ...] = (
    CrossPeriodRefund,
    FeeOnRefund,
    PartialRefund,
    GstOnExemptCard,
    FeeRateMismatch,
    DisputeLostDebit,
    OnHoldDeferred,
    Adjustment,
    OrphanPayment,
    DuplicateOrder,
    CaptureDiffersFromOrder,
    HolidayDelay,
    Rounding,
    NarrationGarbled,
)

REASON_CODES: tuple[str, ...] = tuple(c.code for c in CHAOS_CLASSES)


def all_chaos() -> list[Chaos]:
    return [cls() for cls in CHAOS_CLASSES]


__all__ = ["CHAOS_CLASSES", "REASON_CODES", "all_chaos", "Chaos"]
