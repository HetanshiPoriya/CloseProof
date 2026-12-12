"""FEE_ON_REFUND: the order was fully refunded, but the gateway fee and
the GST on it were never returned."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "FEE_ON_REFUND"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_refund":
            continue
        payment_id = str(row.key("payment_id") or "")
        settled_line = facts.payment_row_for(payment_id)
        if settled_line is None:
            continue
        if facts.settlement_of_row(settled_line) != case.settlement_id:
            continue            # a refund of an earlier batch: another leak
        if row.field("amount") != settled_line.field("amount"):
            continue            # only part of it came back: another leak
        kept = settled_line.field("fee") + settled_line.field("tax")
        yield Candidate(
            code=code,
            rows=[settled_line.fact_id, row.fact_id],
            paise=kept,
            delta_paise=-row.field("amount"),
            terms=[(row.fact_id, "amount", -1)],
            evidence=(
                f"{payment_id} was refunded in full on {facts.refund_date(row)}, "
                f"and its fee of {settled_line.field('fee')} paise plus GST of "
                f"{settled_line.field('tax')} paise stayed deducted"
            ),
        )
