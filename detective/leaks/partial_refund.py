"""PARTIAL_REFUND: part of a payment was refunded out of this batch."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "PARTIAL_REFUND"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_refund":
            continue
        payment_id = str(row.key("payment_id") or "")
        settled_line = facts.payment_row_for(payment_id)
        if settled_line is None:
            continue
        if facts.settlement_of_row(settled_line) != case.settlement_id:
            continue
        if row.field("amount") >= settled_line.field("amount"):
            continue            # the whole payment came back: another leak
        yield Candidate(
            code=code,
            rows=[row.fact_id, settled_line.fact_id],
            paise=row.field("amount"),
            delta_paise=-row.field("amount"),
            terms=[(row.fact_id, "amount", -1)],
            evidence=(
                f"{row.field('amount')} paise of {payment_id}'s "
                f"{settled_line.field('amount')} was refunded on "
                f"{facts.refund_date(row)}"
            ),
        )
