"""HOLIDAY_DELAY: the credit landed later than T+2 working days because
the bank was shut in between. No money is missing; only the date moved.
"""

from __future__ import annotations

from typing import Iterable

from ..case import Case, Finding
from ..view import FactsView

code = "HOLIDAY_DELAY"
LAG_WORKING_DAYS = 2


def findings(case: Case, facts: FactsView) -> Iterable[Finding]:
    if case.credit_fact is None:
        return
    credit = facts.facts.get(case.credit_fact)
    if credit is None or credit.occurred_on is None:
        return
    captures = facts.capture_dates(case.rows)
    if not captures:
        return
    last = max(captures)
    # Name the row that sets the clock, so the verifier can re-derive the
    # due date from the facts rather than from this sentence.
    latest = next(
        (
            row
            for row in case.rows
            if row.kind == "recon_payment"
            and facts.capture_dates([row]) == [last]
        ),
        None,
    )

    due = facts.cal.add_working_days(last, LAG_WORKING_DAYS)
    if credit.occurred_on <= due:
        return

    closed = []
    day = due
    while day < credit.occurred_on:
        reason = facts.cal.why_closed(day)
        if reason:
            closed.append(f"{day.isoformat()} ({reason})")
        day = day.fromordinal(day.toordinal() + 1)
    if not closed:
        return      # late for some other reason; not ours to explain

    yield Finding(
        code=code,
        rows=[credit.fact_id] + ([latest.fact_id] if latest is not None else []),
        paise=0,
        evidence=(
            f"the last payment in this batch was captured on "
            f"{max(captures).isoformat()}, so the credit was due on "
            f"{due.isoformat()}, but the bank was shut on "
            f"{', '.join(closed)}, and it landed on "
            f"{credit.occurred_on.isoformat()}"
        ),
    )
