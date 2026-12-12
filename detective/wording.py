"""Sentences, with the numbers left out.

Every explanation a person reads is a template with placeholders, and
code fills the placeholders in from the facts. The templates here are
the defaults, written by hand. When an LLM is configured it may replace
a template with a better-worded one - but only a template, checked to
contain no digits at all, so a model can never put a number in front of
a user.
"""

from __future__ import annotations

import re

from common.money import rupees

from .case import Candidate, Case, Finding

# Exactly the placeholders a template may use.
FIELDS = ("amount", "rows", "settlement", "evidence")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")

TEMPLATES: dict[str, str] = {
    "FEE_ON_REFUND": (
        "{settlement} is short by {amount}: the gateway fee and the GST on it "
        "were kept on a payment that was refunded in full ({rows})."
    ),
    "PARTIAL_REFUND": (
        "{settlement} is short by {amount} because part of a payment was "
        "refunded inside the same batch ({rows})."
    ),
    "CROSS_PERIOD_REFUND": (
        "{settlement} is short by {amount} because a refund of an earlier "
        "batch's payment was deducted from this one ({rows})."
    ),
    "DISPUTE_LOST_DEBIT": (
        "{settlement} is short by {amount}: a dispute was lost and the amount "
        "was debited back ({rows})."
    ),
    "ADJUSTMENT": (
        "{settlement} differs by {amount} because of a Razorpay adjustment "
        "that belongs to no single payment ({rows})."
    ),
    "ON_HOLD_DEFERRED": (
        "{settlement} is short by {amount} because a payment was held and will "
        "be paid out in a later batch ({rows})."
    ),
    "ORPHAN_PAYMENT": (
        "{settlement} is larger by {amount} than the shop's orders expect: it "
        "contains a payment with no order behind it ({rows})."
    ),
    "CAPTURE_DIFFERS_FROM_ORDER": (
        "{settlement} differs by {amount} because the amount captured is not "
        "the amount the order was raised for ({rows})."
    ),
    "ROUNDING": (
        "{settlement} is {amount} away from everything its rows add up to, "
        "which is a rounding difference and not a missing payment ({rows})."
    ),
    "HOLIDAY_DELAY": (
        "{settlement} arrived later than the usual two working days because "
        "the bank was closed in between ({rows})."
    ),
    "NARRATION_GARBLED": (
        "The bank description for {settlement} does not carry a readable "
        "reference, so it was matched on its amount and date instead ({rows})."
    ),
    "DUPLICATE_ORDER": (
        "The shop's books expect {amount} twice: two orders were raised for "
        "one payment ({rows})."
    ),
    "FEE_RATE_MISMATCH": (
        "The fee charged on {rows} is {amount} away from the rate card for "
        "that method on that date."
    ),
    "GST_ON_EXEMPT_CARD": (
        "GST of {amount} was charged on {rows}, which the rate card exempts."
    ),
}

ACTIONS: dict[str, str] = {
    "FEE_ON_REFUND": (
        "Claim the fee and GST back from Razorpay: the payment was refunded in "
        "full, so neither was earned."
    ),
    "PARTIAL_REFUND": (
        "No action needed on the money. Book the refund against the original "
        "sale so the ledger agrees with the batch."
    ),
    "CROSS_PERIOD_REFUND": (
        "Book this refund against the earlier period's sale, not against this "
        "batch's revenue."
    ),
    "DISPUTE_LOST_DEBIT": (
        "Write off or re-bill this sale, and check whether the dispute can "
        "still be appealed."
    ),
    "ADJUSTMENT": (
        "Ask Razorpay what this adjustment is for, and post it to the right "
        "account once you know."
    ),
    "ON_HOLD_DEFERRED": (
        "Nothing is lost. Expect this amount in a later settlement, and keep it "
        "as a receivable until then."
    ),
    "ROUNDING": (
        "Post this to a rounding account. It is a paisa, and it is real: "
        "CloseProof will not hide it inside a tolerance."
    ),
    "HOLIDAY_DELAY": (
        "No action needed. The delay is a bank holiday, and the amount is "
        "correct."
    ),
    "NARRATION_GARBLED": (
        "No action needed on the money, but ask the bank why the reference is "
        "missing if it keeps happening."
    ),
}


def template_error(code: str, text: str) -> str | None:
    """Why this template cannot be used, or None if it can.

    Called on anything a model produced, before it is ever shown.
    """
    if not isinstance(text, str) or not text.strip():
        return "the template is empty"
    if len(text) > 400:
        return "the template is too long"
    if any(ch.isdigit() for ch in text):
        return "the template contains a digit, and only code may write numbers"
    found = set(PLACEHOLDER.findall(text))
    unknown = sorted(found - set(FIELDS))
    if unknown:
        return f"the template uses unknown placeholders: {', '.join(unknown)}"
    if "{" in PLACEHOLDER.sub("", text) or "}" in PLACEHOLDER.sub("", text):
        return "the template has an unbalanced brace"
    if code in TEMPLATES and "{amount}" in TEMPLATES[code] and "amount" not in found:
        return "the template drops the amount"
    return None


def fill(template: str, values: dict[str, str]) -> str:
    """Put the numbers in. Anything the template did not ask for is left
    out, and anything it asks for that is missing stays blank."""
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), template).strip()


def values_for(reason: Candidate | Finding, case: Case) -> dict[str, str]:
    return {
        "amount": f"INR {rupees(abs(reason.paise))}",
        "rows": ", ".join(reason.rows) if reason.rows else "no row",
        "settlement": case.settlement_id or "this batch",
        "evidence": reason.evidence,
    }


def say(
    reason: Candidate | Finding,
    case: Case,
    templates: dict[str, str] | None = None,
) -> str:
    """The sentence a person reads for one reason."""
    table = {**TEMPLATES, **(templates or {})}
    template = table.get(reason.code)
    if template is None:
        return f"{reason.code}: {reason.evidence}"
    return fill(template, values_for(reason, case))


def action_for(code: str) -> str:
    from outputs.exceptions import ACTIONS as QUEUE_ACTIONS

    return ACTIONS.get(code) or QUEUE_ACTIONS.get(code) or QUEUE_ACTIONS["UNEXPLAINED"]
