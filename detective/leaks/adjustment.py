"""ADJUSTMENT: a Razorpay credit or debit that belongs to no one payment
- a platform fee, a goodwill credit, a shortfall recovered."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "ADJUSTMENT"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if row.kind != "recon_adjustment" or row.key("dispute_id"):
            continue
        if row.field("credit") > 0:
            amount, sign, field, word = row.field("credit"), 1, "credit", "credited"
        elif row.field("debit") > 0:
            amount, sign, field, word = row.field("debit"), -1, "debit", "debited"
        else:
            continue
        yield Candidate(
            code=code,
            rows=[row.fact_id],
            paise=amount,
            delta_paise=sign * amount,
            terms=[(row.fact_id, field, sign)],
            evidence=(
                f"adjustment {row.key('entity_id')} {word} {amount} paise in this "
                "settlement, with no payment attached to it"
            ),
        )
