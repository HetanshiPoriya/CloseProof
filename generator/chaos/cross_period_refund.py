"""CROSS_PERIOD_REFUND: a refund started in one period, deducted in a later
settlement. Razorpay's own blog calls this the top cause of unresolved
mismatches for Indian merchants."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import CLAIM_REFUND, CLAIM_ROW, Chaos


class CrossPeriodRefund(Chaos):
    code = "CROSS_PERIOD_REFUND"
    min_gap_days = 7

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        out = []
        for earlier in self.earlier_settlements(ctx, settlement, self.min_gap_days):
            for pid in earlier.payment_ids:
                payment = ctx.payments.get(pid)
                if (
                    payment
                    and payment.order_id
                    and not ctx.is_claimed(CLAIM_REFUND, pid)
                    and not ctx.is_claimed(CLAIM_ROW, pid)
                ):
                    out.append((earlier, payment))
        return out

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        origin, payment = ctx.rng.choice(candidates)
        ctx.claim(CLAIM_REFUND, payment.payment_id)
        ctx.claim(CLAIM_ROW, payment.payment_id)

        refund_id = ctx.ids.refund()
        amount = payment.amount_paise
        self.new_row(
            ctx,
            settlement,
            entity_id=refund_id,
            type="refund",
            debit=amount,
            amount=amount,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )
        ctx.orders[payment.order_id].status = "refunded"

        days = (settlement.settled_at - origin.settled_at).days
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[refund_id, payment.payment_id],
                paise=amount,
                delta_paise=-amount,
                note=(
                    f"refund {refund_id} of {payment.payment_id} "
                    f"(settled in {origin.settlement_id}, {days} days earlier) "
                    f"is deducted from {settlement.settlement_id}"
                ),
                extra={
                    "origin_settlement_id": origin.settlement_id,
                    "origin_settled_at": origin.settled_at.isoformat(),
                    "days_later": days,
                    "crosses_month": origin.settled_at.month != settlement.settled_at.month,
                },
            )
        ]
