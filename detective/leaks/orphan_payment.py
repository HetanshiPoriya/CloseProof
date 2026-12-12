"""ORPHAN_PAYMENT: money arrived for a payment the shop's system never
recorded an order for."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "ORPHAN_PAYMENT"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_payment" or facts.is_held(row):
            continue
        if facts.order_of(row) is not None:
            continue
        net = row.field("amount") - row.field("fee") - row.field("tax")
        payment = facts.payment_of(row)
        method = payment.key("method") if payment is not None else "unknown"
        yield Candidate(
            code=code,
            rows=[row.fact_id],
            paise=net,
            delta_paise=row.field("amount"),
            terms=[(row.fact_id, "amount", 1)],
            evidence=(
                f"{row.key('payment_id')} ({method}) settled {net} paise net, but "
                "the shop's system has no order for it, so the books never "
                "expected the money"
            ),
        )
