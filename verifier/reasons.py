"""Check 5: reasons are true.

A certificate may cite reason codes. Each code has a check here that
re-derives it from the rows, in integer paise. A code with no check
cannot be accepted: the verifier does not take a reason on trust.
"""

from __future__ import annotations

from typing import Callable

from common.rate_card import RateCard
from store.db import Fact

# A check returns None when the reason holds, or why it does not.
Check = Callable[[dict, dict[str, Fact], RateCard], str | None]


def _rows(reason: dict, facts: dict[str, Fact], kind: str | None = None) -> list[Fact]:
    out = []
    for row_id in reason.get("rows", []):
        fact = facts.get(row_id)
        if fact is not None and (kind is None or fact.kind == kind):
            out.append(fact)
    return out


def _quote(fact: Fact, payment: Fact, card: RateCard):
    return card.quote(
        method=str(payment.key("method")),
        amount_paise=fact.field("amount"),
        on=payment.occurred_on or fact.occurred_on,   # the capture date
        card_type=payment.key("card_type"),
        international=bool(payment.key("international")),
    )


def _payment_of(row: Fact, facts: dict[str, Fact]) -> Fact | None:
    payment_id = row.key("payment_id")
    return facts.get(f"payment:{payment_id}") if payment_id else None


def fee_on_refund(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """The payment must really be refunded, and the paise claimed must be
    that payment's fee plus tax."""
    payments = _rows(reason, facts, "recon_payment")
    if not payments:
        return "no settled payment row was named"
    row = payments[0]
    refunds = [
        fact
        for fact in facts.values()
        if fact.kind == "recon_refund"
        and fact.key("payment_id") == row.key("payment_id")
    ]
    if not refunds:
        return f"{row.key('payment_id')} has no refund row"
    refunded = sum(r.field("amount") for r in refunds)
    if refunded != row.field("amount"):
        return (
            f"{row.key('payment_id')} was refunded {refunded} of "
            f"{row.field('amount')} paise, so it is not a full refund"
        )
    kept = row.field("fee") + row.field("tax")
    claimed = int(reason.get("paise", kept))
    if claimed != kept:
        return f"the fee and GST kept are {kept} paise, not {claimed}"
    return None


def gst_on_exempt_card(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """The rate card must exempt this payment, and tax must have been charged."""
    rows = _rows(reason, facts, "recon_payment")
    if not rows:
        return "no settled payment row was named"
    row = rows[0]
    payment = _payment_of(row, facts)
    if payment is None:
        return f"the payment for {row.key('entity_id')} is not in the store"
    quote = _quote(row, payment, card)
    if not quote.gst_exempt_by:
        return "the rate card does not exempt this payment from GST"
    if row.field("tax") == 0:
        return "no GST was charged, so there is nothing to claim"
    claimed = int(reason.get("paise", row.field("tax")))
    if claimed != row.field("tax"):
        return f"the GST charged is {row.field('tax')} paise, not {claimed}"
    return None


def fee_rate_mismatch(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """The fee charged must really differ from the rate card, by the paise
    claimed."""
    rows = _rows(reason, facts, "recon_payment")
    if not rows:
        return "no settled payment row was named"
    row = rows[0]
    payment = _payment_of(row, facts)
    if payment is None:
        return f"the payment for {row.key('entity_id')} is not in the store"
    quote = _quote(row, payment, card)
    charged = row.field("fee") + row.field("tax")
    expected = quote.fee_paise + quote.tax_paise
    if charged == expected:
        return f"the fee matches rule {quote.rule_id}; there is no mismatch"
    claimed = int(reason.get("paise", abs(charged - expected)))
    if claimed != abs(charged - expected):
        return (
            f"the difference against rule {quote.rule_id} is "
            f"{abs(charged - expected)} paise, not {claimed}"
        )
    return None


CHECKS: dict[str, Check] = {
    "FEE_ON_REFUND": fee_on_refund,
    "GST_ON_EXEMPT_CARD": gst_on_exempt_card,
    "FEE_RATE_MISMATCH": fee_rate_mismatch,
}
