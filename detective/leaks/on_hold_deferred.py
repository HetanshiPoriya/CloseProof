"""ON_HOLD_DEFERRED: Razorpay held a payment, so this batch is short by
its net amount. The same payment turns up, released, in a later one.

Both sides are findings rather than gap candidates, and that is a
deliberate decision. Held money was never due in this batch, so the
certificate that proves this batch's credit must not name the held
payment's order - the batch where the money is actually paid out names
it, and no fact may be claimed twice. The shop still needs to be told
that the batch is short and why, which is what these findings say.
"""

from __future__ import annotations

from typing import Iterable

from ..case import Case, Finding
from ..view import FactsView

code = "ON_HOLD_DEFERRED"


def findings(case: Case, facts: FactsView) -> Iterable[Finding]:
    for row in case.rows:
        if row.kind != "recon_payment":
            continue
        net = row.field("amount") - row.field("fee") - row.field("tax")
        payment_id = str(row.key("payment_id") or "")

        if facts.is_held(row):
            # The batch that lost the money.
            later = [
                other
                for other in facts.payment_rows_by_payment.get(payment_id, [])
                if not facts.is_held(other)
            ]
            where = facts.settlement_of_row(later[0]) if later else None
            yield Finding(
                code=code,
                rows=[row.fact_id],
                paise=net,
                evidence=(
                    f"{payment_id} is marked on hold in this settlement, so its "
                    f"net {net} paise was not paid out"
                    + (f", and it is released in {where}" if where else " yet")
                ),
            )
            continue

        # The batch that got it later.
        held = [
            other
            for other in facts.payment_rows_by_payment.get(payment_id, [])
            if facts.is_held(other)
        ]
        if not held:
            continue
        where = facts.settlement_of_row(held[0]) or "an earlier batch"
        yield Finding(
            code=code,
            rows=[row.fact_id, held[0].fact_id],
            paise=net,
            evidence=(
                f"{payment_id} was held in {where} and released here, so this "
                f"settlement carries {net} paise of an earlier batch's sales"
            ),
        )
