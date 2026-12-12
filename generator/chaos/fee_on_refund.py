"""FEE_ON_REFUND: the order is fully refunded, but the gateway fee and the
GST on it are not returned. The bank credit is short by fee + GST."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import CLAIM_REFUND, Chaos


class FeeOnRefund(Chaos):
    code = "FEE_ON_REFUND"

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        return [
            p
            for p in self.free_payments(ctx, settlement)
            if p.fee_paise + p.tax_paise > 0
        ]

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        payment = ctx.rng.choice(candidates)
        ctx.claim(CLAIM_REFUND, payment.payment_id)
        ctx.claim("row_touched", payment.payment_id)

        refund_id = ctx.ids.refund()
        kept = payment.fee_paise + payment.tax_paise
        self.new_row(
            ctx,
            settlement,
            entity_id=refund_id,
            type="refund",
            debit=payment.amount_paise,
            amount=payment.amount_paise,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )
        ctx.orders[payment.order_id].status = "refunded"

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id, refund_id],
                paise=kept,
                delta_paise=-payment.amount_paise,
                note=(
                    f"{payment.payment_id} was fully refunded by {refund_id}, "
                    f"but its fee {payment.fee_paise} and GST {payment.tax_paise} "
                    "paise were kept"
                ),
                extra={
                    "refund_paise": payment.amount_paise,
                    "fee_paise": payment.fee_paise,
                    "tax_paise": payment.tax_paise,
                },
            )
        ]
