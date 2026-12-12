"""PARTIAL_REFUND: part of a payment is refunded, so the settlement is short
by that part."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import CLAIM_REFUND, Chaos


class PartialRefund(Chaos):
    code = "PARTIAL_REFUND"

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        return [p for p in self.free_payments(ctx, settlement) if p.amount_paise >= 20000]

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        payment = ctx.rng.choice(candidates)
        ctx.claim(CLAIM_REFUND, payment.payment_id)
        ctx.claim("row_touched", payment.payment_id)

        share = ctx.rng.choice([25, 30, 40, 50, 60, 70])
        part = max(10000, (payment.amount_paise * share // 100) // 100 * 100)
        part = min(part, payment.amount_paise - 100)

        refund_id = ctx.ids.refund()
        self.new_row(
            ctx,
            settlement,
            entity_id=refund_id,
            type="refund",
            debit=part,
            amount=part,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )
        ctx.orders[payment.order_id].status = "partially_refunded"

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[refund_id, payment.payment_id],
                paise=part,
                delta_paise=-part,
                note=(
                    f"{refund_id} refunds {part} of {payment.amount_paise} paise "
                    f"on {payment.payment_id} ({share}%)"
                ),
                extra={"share_pct": share, "payment_paise": payment.amount_paise},
            )
        ]
