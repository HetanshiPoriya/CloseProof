"""ON_HOLD_DEFERRED: Razorpay holds a payment, so this settlement is short by
its net amount, and a later settlement is over by the same amount."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos


class OnHoldDeferred(Chaos):
    code = "ON_HOLD_DEFERRED"

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self.free_payments(ctx, settlement)) and bool(
            self.later_settlements(ctx, settlement)
        )

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        later = self.later_settlements(ctx, settlement)
        payment = self.pick_payment(ctx, settlement)
        if payment is None or not later:
            return []

        # Release in a settlement a few working days out, not the very next one.
        release = later[min(len(later) - 1, ctx.rng.randrange(1, 4))]

        held_row = next(
            r
            for r in ctx.recon
            if r.type == "payment" and r.payment_id == payment.payment_id
        )
        held_row.on_hold = 1
        held_row.credit = 0

        net = payment.net_paise
        self.new_row(
            ctx,
            release,
            entity_id=f"{payment.payment_id}-rel",
            type="payment",
            credit=net,
            amount=payment.amount_paise,
            fee=payment.fee_paise,
            tax=payment.tax_paise,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )

        days = (release.settled_at - settlement.settled_at).days
        shared = {
            "held_in": settlement.settlement_id,
            "released_in": release.settlement_id,
            "days_held": days,
            "net_paise": net,
        }
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id],
                paise=net,
                delta_paise=-net,
                note=(
                    f"{payment.payment_id} was held, so {settlement.settlement_id} "
                    f"is short by its net {net} paise"
                ),
                extra={**shared, "side": "held"},
            ),
            Injection(
                code=self.code,
                settlement_id=release.settlement_id,
                rows=[f"{payment.payment_id}-rel", payment.payment_id],
                paise=net,
                delta_paise=net,
                note=(
                    f"the held {payment.payment_id} was released here, so "
                    f"{release.settlement_id} is over by {net} paise"
                ),
                extra={**shared, "side": "released"},
            ),
        ]
