"""CAPTURE_DIFFERS_FROM_ORDER: the amount captured is not the order
total, usually a coupon or loyalty points applied at the payment step."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "CAPTURE_DIFFERS_FROM_ORDER"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_payment" or facts.is_held(row):
            continue
        order = facts.order_of(row)
        if order is None or order.field("amount") == row.field("amount"):
            continue
        difference = order.field("amount") - row.field("amount")
        yield Candidate(
            code=code,
            rows=[row.fact_id, order.fact_id],
            paise=abs(difference),
            delta_paise=-difference,
            terms=[
                (order.fact_id, "amount", -1),
                (row.fact_id, "amount", 1),
            ],
            evidence=(
                f"order {order.key('order_id')} is {order.field('amount')} paise "
                f"but {row.key('payment_id')} captured {row.field('amount')}, a "
                f"difference of {abs(difference)}"
            ),
        )
