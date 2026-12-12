"""NARRATION_GARBLED: the bank's description does not carry the UTR the
settlement report gives, so the two could not be linked by reference.
"""

from __future__ import annotations

import re
from typing import Iterable

from ..case import Case, Finding
from ..view import FactsView

code = "NARRATION_GARBLED"
NOT_ALNUM = re.compile(r"[^A-Z0-9]")


def findings(case: Case, facts: FactsView) -> Iterable[Finding]:
    if case.credit_fact is None:
        return
    credit = facts.facts.get(case.credit_fact)
    utr = facts.utr_of(case.rows)
    if credit is None or not utr:
        return
    # Name a row that carries the UTR, so the verifier can look it up.
    carrier = next(
        (row for row in case.rows if str(row.key("settlement_utr") or "") == utr),
        None,
    )

    narration = str(credit.key("narration") or "")
    ref = str(credit.key("ref_no") or "")
    if utr in narration.upper() or utr == ref:
        return      # the reference is there to read

    # The reference is not in the text as written. CloseProof reads a
    # bank line three ways, so it may still have recovered it by taking
    # the punctuation out - a feed that splits a UTR in half, say. Either
    # way the text is not what the settlement report says it is, and the
    # shop is told so.
    squashed = NOT_ALNUM.sub("", narration.upper())
    recovered = utr in squashed
    yield Finding(
        code=code,
        rows=[credit.fact_id] + ([carrier.fact_id] if carrier is not None else []),
        paise=0,
        evidence=(
            f"the settlement report gives UTR {utr}, but the bank text reads "
            f"\"{narration}\""
            + (f" with reference \"{ref}\"" if ref else " with no reference")
            + (
                ", so the reference only reads once its punctuation is taken "
                "out, which is how this match was made"
                if recovered
                else ", so the two cannot be linked by reference at all"
            )
        ),
    )
