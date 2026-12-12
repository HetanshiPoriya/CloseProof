"""ORPHAN_PAYMENT: the customer paid, but the shop's system never saved the
order. The bank holds money the shop's books cannot explain."""

from __future__ import annotations

from ..clean import _captured_at, _method, payment_row, price
from ..context import GenContext
from ..models import Injection, Payment, Settlement
from .base import Chaos


class OrphanPayment(Chaos):
    code = "ORPHAN_PAYMENT"

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return True

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        from ..clean import _amount_paise

        method, card_type, network, international = _method(ctx)
        payment = Payment(
            payment_id=ctx.ids.payment(),
            order_id=None,
            amount_paise=_amount_paise(ctx),
            method=method,
            card_type=card_type,
            card_network=network,
            international=international,
            captured_at=_captured_at(ctx, settlement.batch_date),
            is_orphan=True,
        )
        price(ctx, payment)
        payment.ledger_settlement_id = settlement.settlement_id
        ctx.payments[payment.payment_id] = payment
        settlement.payment_ids.append(payment.payment_id)
        ctx.claim("row_touched", payment.payment_id)
        ctx.add_recon_row(payment_row(ctx, payment, settlement))

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id],
                paise=payment.net_paise,
                delta_paise=payment.net_paise,
                note=(
                    f"{payment.payment_id} was captured and settled, but no order "
                    "exists for it in the shop's system"
                ),
                extra={
                    "amount_paise": payment.amount_paise,
                    "net_paise": payment.net_paise,
                    "method": payment.method,
                },
            )
        ]
