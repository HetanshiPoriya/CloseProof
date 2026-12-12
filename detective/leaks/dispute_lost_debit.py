"""DISPUTE_LOST_DEBIT: a chargeback was lost, so the disputed amount was
taken back out of the merchant's money."""

from __future__ import annotations

from typing import Iterable

from ..case import Candidate, Case
from ..view import FactsView

code = "DISPUTE_LOST_DEBIT"


def generate(case: Case, facts: FactsView) -> Iterable[Candidate]:
    for row in case.rows:
        if not row.key("dispute_id") or row.field("debit") <= 0:
            continue
        payment_id = str(row.key("payment_id") or "")
        payment = facts.payments.get(payment_id)
        network = payment.key("card_network") if payment is not None else None
        yield Candidate(
            code=code,
            rows=[row.fact_id] + ([f"payment:{payment_id}"] if payment else []),
            paise=row.field("debit"),
            delta_paise=-row.field("debit"),
            terms=[(row.fact_id, "debit", -1)],
            evidence=(
                f"dispute {row.key('dispute_id')} on {payment_id}"
                + (f" ({network})" if network else "")
                + f" was lost, and {row.field('debit')} paise was debited"
            ),
        )
