"""Tier 3: subset-sum.

For a bank credit whose lines are not grouped in the files, find which
rows add up to it. The answer is used only if exactly one group fits,
in both directions: one group for this credit, and one credit for this
group. A second possibility anywhere means the case is ambiguous and
goes to a person, which is how a decoy is defeated rather than guessed
at.
"""

from __future__ import annotations

from datetime import timedelta

from store.db import Fact

from .certificate import LINK_SETTLEMENT_BANK, CertIds, Leftover, Proposal
from .index import FactIndex, row_effect, terms_for
from .subsetsum import Candidate, find_members
from .tier1_keys import TierOutput

TIER = "tier3"

# Candidates must be dated near the credit. The windows are tried in
# order, narrowest first, and a window is only widened when nothing fits
# at all: widening can add answers but never remove one, so a wider
# window cannot rescue a case that is already ambiguous. Starting narrow
# also keeps the search small, which is what keeps it fast and exact.
WINDOWS = (0, 2, 7)
WINDOW_DAYS = WINDOWS[-1]


def _candidates_for(
    index: FactIndex, credit: Fact, used: set[str], window: int
) -> list[Fact]:
    day = credit.occurred_on
    rows = []
    for row in index.loose_rows:
        if row.fact_id in used:
            continue
        if day is not None and row.occurred_on is not None:
            if abs((row.occurred_on - day).days) > window:
                continue
        rows.append(row)
    return rows


def run(index: FactIndex, ids: CertIds, done: TierOutput) -> TierOutput:
    out = TierOutput()
    if not index.loose_rows:
        return out

    used: set[str] = set()
    open_credits = [
        credit
        for credit in index.bank_credits
        if credit.fact_id not in done.matched_bank_credits
    ]
    # Settle the smallest credits first: fewer candidates, fewer ways to be
    # ambiguous, and the order never depends on the file's order.
    open_credits.sort(key=lambda c: (c.amount_paise, c.fact_id))

    for credit in open_credits:
        result = None
        rows: list[Fact] = []
        window = WINDOWS[0]
        for window in WINDOWS:
            rows = _candidates_for(index, credit, used, window)
            if not rows:
                continue
            result = find_members(
                credit.amount_paise,
                [Candidate(row.fact_id, row_effect(row)) for row in rows],
            )
            if result.status != "NO_SOLUTION":
                break
        if result is None:
            continue
        by_id = {row.fact_id: row for row in rows}

        if result.status == "UNIQUE":
            members = [by_id[fact_id] for fact_id in result.members or []]
            twin = _another_credit_fits(
                index, open_credits, credit, members, used, window
            )
            if twin is not None:
                out.leftovers.append(
                    Leftover(
                        kind="subset_fits_two_credits",
                        link=LINK_SETTLEMENT_BANK,
                        rows=[credit.fact_id] + [m.fact_id for m in members],
                        gap_paise=credit.amount_paise,
                        status="AMBIGUOUS",
                        reason_code="AMBIGUOUS",
                        note=(
                            f"the same group of {len(members)} lines adds up to "
                            f"{credit.key('line_id')} and to "
                            f"{twin.key('line_id')}; Tier 3 will not guess"
                        ),
                        candidates=[credit.fact_id, twin.fact_id],
                    )
                )
                continue

            terms = [term for row in members for term in terms_for(row)]
            out.proposals.append(
                Proposal(
                    cert_id=ids.next(),
                    claim=(
                        f"bank credit {credit.key('line_id')} is the group of "
                        f"{len(members)} settlement lines that add up to it"
                    ),
                    link=LINK_SETTLEMENT_BANK,
                    target_fact=credit.fact_id,
                    terms=terms,
                    proposed_by=f"tier3_subset:{result.backend}",
                    tier=TIER,
                    left_fact=f"subset:{credit.key('line_id')}",
                    right_fact=credit.fact_id,
                    date_window_days=max(window, 1),
                    detail=(
                        f"{len(members)} of {result.candidates} candidate lines "
                        f"within {window} days, unique in {result.seconds:.3f}s"
                    ),
                )
            )
            out.matched_bank_credits.add(credit.fact_id)
            used |= {row.fact_id for row in members}
            continue

        if result.status == "AMBIGUOUS":
            out.leftovers.append(
                Leftover(
                    kind="subset_sum_ambiguous",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[credit.fact_id],
                    gap_paise=credit.amount_paise,
                    status="AMBIGUOUS",
                    reason_code="AMBIGUOUS",
                    note=(
                        f"{len(result.members or [])} lines add up to "
                        f"{credit.key('line_id')}, but so do "
                        f"{len(result.second or [])} others; Tier 3 will not guess"
                    ),
                    candidates=sorted(
                        set(result.members or []) | set(result.second or [])
                    ),
                )
            )
        elif result.status == "NO_SOLUTION":
            out.leftovers.append(
                Leftover(
                    kind="no_subset_fits",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[credit.fact_id],
                    gap_paise=credit.amount_paise,
                    reason_code="UNMATCHED_BANK_CREDIT",
                    note=(
                        f"no group of the {result.candidates} settlement lines "
                        f"near {credit.key('line_id')} adds up to it exactly"
                    ),
                )
            )
        elif result.status in ("TIMEOUT", "TOO_MANY_CANDIDATES"):
            out.leftovers.append(
                Leftover(
                    kind="subset_sum_gave_up",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[credit.fact_id],
                    gap_paise=credit.amount_paise,
                    note=(
                        f"the subset-sum solver returned {result.status} for "
                        f"{credit.key('line_id')} with {result.candidates} "
                        "candidate lines"
                    ),
                )
            )
    return out


def _another_credit_fits(
    index: FactIndex,
    open_credits: list[Fact],
    credit: Fact,
    members: list[Fact],
    used: set[str],
    window: int,
) -> Fact | None:
    """Uniqueness, read the other way round: could this same group be some
    other credit? Two credits of the same amount in the window make the
    answer a guess, so there is no answer."""
    total = sum(row_effect(row) for row in members)
    day = credit.occurred_on
    for other in open_credits:
        if other.fact_id == credit.fact_id or other.fact_id in index.bank_debits:
            continue
        if other.amount_paise != total:
            continue
        if day is not None and other.occurred_on is not None:
            if abs((other.occurred_on - day).days) > window:
                continue
        if other.fact_id in used:
            continue
        return other
    return None
