"""CROSS_PERIOD_REFUND: a refund of a payment that was settled in an
earlier batch, deducted from this one. The Razorpay blog calls this the
top cause of unresolved mismatches for Indian merchants."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "CROSS_PERIOD_REFUND"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_refund":
            continue
        payment_id = str(row.key("payment_id") or "")
        settled_line = facts.payment_row_for(payment_id)
        origin = (
            facts.settlement_of_row(settled_line) if settled_line is not None else None
        )
        if origin == case.settlement_id:
            continue            # refunded out of its own batch: another leak

        where = origin or "a batch we do not hold"
        when = ""
        if settled_line is not None and settled_line.occurred_on and row.occurred_on:
            days = (row.occurred_on - settled_line.occurred_on).days
            when = f", {days} days after it settled"
        yield Candidate(
            code=code,
            rows=[row.fact_id] + ([settled_line.fact_id] if settled_line else []),
            paise=row.field("amount"),
            delta_paise=-row.field("amount"),
            terms=[(row.fact_id, "amount", -1)],
            evidence=(
                f"{row.key('entity_id')} refunds {payment_id}, which settled in "
                f"{where}{when}, so the deduction lands in this batch instead"
            ),
        )
