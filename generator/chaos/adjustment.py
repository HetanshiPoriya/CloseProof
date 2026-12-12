"""ADJUSTMENT: a Razorpay credit or debit adjustment, with no link to any one
payment."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos

REASONS = (
    "monthly platform fee",
    "goodwill credit",
    "chargeback handling fee",
    "earlier shortfall recovered",
    "annual maintenance charge",
)


class Adjustment(Chaos):
    code = "ADJUSTMENT"

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return ctx.credit_paise(settlement.settlement_id) > 0

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        amount = ctx.rng.choice([10000, 25000, 50000, 118000, 236000, 500000])
        is_credit = ctx.rng.random() < 0.35
        adj_id = ctx.ids.adjustment()
        reason = ctx.rng.choice(REASONS)

        self.new_row(
            ctx,
            settlement,
            entity_id=adj_id,
            type="adjustment",
            debit=0 if is_credit else amount,
            credit=amount if is_credit else 0,
            amount=amount,
        )
        delta = amount if is_credit else -amount
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[adj_id],
                paise=amount,
                delta_paise=delta,
                note=(
                    f"{adj_id} is a {'credit' if is_credit else 'debit'} adjustment "
                    f"of {amount} paise ({reason})"
                ),
                extra={
                    "direction": "credit" if is_credit else "debit",
                    "reason": reason,
                },
            )
        ]
