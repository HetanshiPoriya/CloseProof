"""DUPLICATE_ORDER: a webhook retry saved the same order twice, so the shop's
books expect double the money for one payment. The duplicate keeps the
original receipt, which is how it can be found."""

from __future__ import annotations

from datetime import timedelta

from ..context import GenContext
from ..models import Injection, Order, Settlement
from .base import Chaos


class DuplicateOrder(Chaos):
    code = "DUPLICATE_ORDER"

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        payment = self.pick_payment(ctx, settlement)
        if payment is None or not payment.order_id:
            return []
        original = ctx.orders[payment.order_id]

        twin = Order(
            order_id=ctx.ids.order(),
            receipt=original.receipt,
            created_at=original.created_at + timedelta(seconds=ctx.rng.randrange(2, 90)),
            amount_paise=original.amount_paise,
            status="paid",
            is_duplicate_of=original.order_id,
        )
        ctx.orders[twin.order_id] = twin
        ctx.phantom_orders[twin.order_id] = settlement.settlement_id

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[twin.order_id, original.order_id],
                paise=twin.amount_paise,
                delta_paise=-twin.amount_paise,
                note=(
                    f"{twin.order_id} duplicates {original.order_id} "
                    f"(same receipt {twin.receipt}); only one payment exists"
                ),
                extra={
                    "receipt": twin.receipt,
                    "payment_id": payment.payment_id,
                    "duplicate_of": original.order_id,
                },
            )
        ]
