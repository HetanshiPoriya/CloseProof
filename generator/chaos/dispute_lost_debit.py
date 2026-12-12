"""DISPUTE_LOST_DEBIT: a chargeback was lost, so the disputed amount is taken
out of the merchant's money in a later settlement."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import CLAIM_REFUND, CLAIM_ROW, Chaos


class DisputeLostDebit(Chaos):
    code = "DISPUTE_LOST_DEBIT"
    min_gap_days = 5

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        out = []
        for earlier in self.earlier_settlements(ctx, settlement, self.min_gap_days):
            for pid in earlier.payment_ids:
                payment = ctx.payments.get(pid)
                if (
                    payment
                    and payment.order_id
                    and payment.method == "card"
                    and not ctx.is_claimed(CLAIM_ROW, pid)
                    and not ctx.is_claimed(CLAIM_REFUND, pid)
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
        ctx.claim(CLAIM_ROW, payment.payment_id)
        ctx.claim(CLAIM_REFUND, payment.payment_id)

        dispute_id = ctx.ids.dispute()
        amount = payment.amount_paise
        self.new_row(
            ctx,
            settlement,
            entity_id=dispute_id,
            type="adjustment",
            debit=amount,
            amount=amount,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
            dispute_id=dispute_id,
        )
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[dispute_id, payment.payment_id],
                paise=amount,
                delta_paise=-amount,
                note=(
                    f"chargeback {dispute_id} on {payment.payment_id} "
                    f"(settled in {origin.settlement_id}) was lost and debited"
                ),
                extra={
                    "origin_settlement_id": origin.settlement_id,
                    "card_network": payment.card_network,
                },
            )
        ]
