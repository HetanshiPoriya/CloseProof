"""CAPTURE_DIFFERS_FROM_ORDER: the captured amount is not the order total, for
example after a coupon was applied at the payment step."""

from __future__ import annotations

from ..clean import price, refresh_payment_row
from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos

REASONS = ("coupon applied at checkout", "loyalty points redeemed", "partial capture")


class CaptureDiffersFromOrder(Chaos):
    code = "CAPTURE_DIFFERS_FROM_ORDER"

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        return [p for p in self.free_payments(ctx, settlement) if p.amount_paise >= 50000]

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        payment = ctx.rng.choice(candidates)
        ctx.claim("row_touched", payment.payment_id)

        order = ctx.orders[payment.order_id]
        share = ctx.rng.choice([5, 10, 12, 15, 20])
        discount = max(100, (order.amount_paise * share // 100) // 100 * 100)
        discount = min(discount, order.amount_paise - 10000)

        payment.amount_paise = order.amount_paise - discount
        price(ctx, payment)
        refresh_payment_row(ctx, payment)

        reason = ctx.rng.choice(REASONS)
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id, order.order_id],
                paise=discount,
                delta_paise=-discount,
                note=(
                    f"{payment.payment_id} captured {payment.amount_paise} paise "
                    f"against order {order.order_id} of {order.amount_paise} "
                    f"paise ({reason}, {share}%)"
                ),
                extra={
                    "order_paise": order.amount_paise,
                    "captured_paise": payment.amount_paise,
                    "reason": reason,
                },
            )
        ]
