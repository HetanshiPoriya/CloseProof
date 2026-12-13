"""Check 5: reasons are true.

A certificate may cite reason codes. Each code has a check here that
re-derives it from the rows, in integer paise. A code with no check
cannot be accepted: the verifier does not take a reason on trust.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Callable

from common.bankcal import BankCalendar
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


def _first(reason: dict, facts: dict[str, Fact], *kinds: str) -> Fact | None:
    for row_id in reason.get("rows", []):
        fact = facts.get(row_id)
        if fact is not None and fact.kind in kinds:
            return fact
    return None


def _claims(reason: dict, paise: int, what: str) -> str | None:
    claimed = int(reason.get("paise", paise))
    if claimed != paise:
        return f"the {what} is {paise} paise, not {claimed}"
    return None


def _settled_line_for(row: Fact, facts: dict[str, Fact]) -> Fact | None:
    """The one settled line for this row's payment, if there is exactly one."""
    payment_id = row.key("payment_id")
    if not payment_id:
        return None
    lines = [
        fact
        for fact in facts.values()
        if fact.kind == "recon_payment" and fact.key("payment_id") == payment_id
    ]
    return lines[0] if len(lines) == 1 else None


def _net(row: Fact) -> int:
    return row.field("amount") - row.field("fee") - row.field("tax")


_CAL: BankCalendar | None = None


def _calendar() -> BankCalendar:
    """The verifier reads the holiday list itself, as it reads the rate
    card itself. It never takes a date claim on trust."""
    global _CAL
    if _CAL is None:
        _CAL = BankCalendar.load()
    return _CAL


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


def partial_refund(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """Part of a payment came back, out of the batch that settled it."""
    refund = _first(reason, facts, "recon_refund")
    if refund is None:
        return "no refund row was named"
    line = _settled_line_for(refund, facts)
    if line is None:
        return f"{refund.key('payment_id')} has no single settled line"
    if line.key("settlement_id") != refund.key("settlement_id"):
        return "the payment settled in another batch, so this is not a partial refund"
    if refund.field("amount") >= line.field("amount"):
        return (
            f"{refund.field('amount')} paise is the whole of "
            f"{line.field('amount')}, so the refund is not partial"
        )
    return _claims(reason, refund.field("amount"), "refund")


def cross_period_refund(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """A refund deducted from a batch other than the one that settled it."""
    refund = _first(reason, facts, "recon_refund")
    if refund is None:
        return "no refund row was named"
    line = _settled_line_for(refund, facts)
    if line is not None and line.key("settlement_id") == refund.key("settlement_id"):
        return "the payment settled in this same batch, so no period is crossed"
    return _claims(reason, refund.field("amount"), "refund")


def dispute_lost_debit(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """A dispute was lost and the money was taken back."""
    row = _first(reason, facts, "recon_adjustment")
    if row is None:
        return "no adjustment row was named"
    if not row.key("dispute_id"):
        return f"{row.key('entity_id')} carries no dispute id"
    if row.field("debit") <= 0:
        return f"{row.key('entity_id')} debits nothing"
    return _claims(reason, row.field("debit"), "debit")


def adjustment(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """A Razorpay adjustment that belongs to no one payment."""
    row = _first(reason, facts, "recon_adjustment")
    if row is None:
        return "no adjustment row was named"
    if row.key("dispute_id"):
        return "this adjustment is a dispute, which has its own reason code"
    moved = row.field("credit") or row.field("debit")
    if not moved:
        return f"{row.key('entity_id')} moves no money"
    return _claims(reason, moved, "adjustment")


def on_hold_deferred(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """Either the batch that lost the money, or the one that got it late.

    Both are checked against the `on_hold` flag on the rows themselves.
    """
    rows = _rows(reason, facts, "recon_payment")
    if not rows:
        return "no settled payment row was named"
    held = [row for row in rows if int(row.key("on_hold") or 0)]
    free = [row for row in rows if not int(row.key("on_hold") or 0)]
    if len(rows) == 1:
        if not held:
            return f"{rows[0].key('payment_id')} is not marked on hold"
        return _claims(reason, _net(held[0]), "net amount held back")
    if not held or not free:
        return "a release needs one held row and one paid row"
    if held[0].key("payment_id") != free[0].key("payment_id"):
        return "the held row and the paid row are different payments"
    if held[0].key("settlement_id") == free[0].key("settlement_id"):
        return "both rows are in the same batch, so nothing was deferred"
    return _claims(reason, _net(free[0]), "net amount released")


def orphan_payment(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """Money settled for a payment the shop never raised an order for."""
    row = _first(reason, facts, "recon_payment")
    if row is None:
        return "no settled payment row was named"
    order_id = row.key("order_id")
    if order_id and facts.get(f"order:{order_id}") is not None:
        return f"{order_id} is in the shop's books, so this is not an orphan"
    payment = _payment_of(row, facts)
    if payment is not None and payment.key("order_id"):
        return (
            f"{payment.key('payment_id')} names order "
            f"{payment.key('order_id')}, so this is not an orphan"
        )
    return _claims(reason, _net(row), "net amount settled")


def capture_differs_from_order(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """The amount captured is not the amount the order was raised for."""
    row = _first(reason, facts, "recon_payment")
    order = _first(reason, facts, "order")
    if row is None:
        return "no settled payment row was named"
    if order is None:
        order_id = row.key("order_id")
        order = facts.get(f"order:{order_id}") if order_id else None
    if order is None:
        return "no order was named, and the row does not point at one"
    difference = order.field("amount") - row.field("amount")
    if difference == 0:
        return (
            f"{order.key('order_id')} and {row.key('payment_id')} are both "
            f"{row.field('amount')} paise"
        )
    return _claims(reason, abs(difference), "difference")


def duplicate_order(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """Two orders, one receipt, one payment between them."""
    orders = _rows(reason, facts, "order")
    if len(orders) < 2:
        return "a duplicate needs two orders"
    receipts = {str(order.key("receipt")) for order in orders}
    if len(receipts) != 1:
        return "these orders do not share a receipt"
    unpaid = [
        order
        for order in orders
        if not any(
            fact.kind == "payment" and fact.key("order_id") == order.key("order_id")
            for fact in facts.values()
        )
    ]
    if not unpaid:
        return "every one of these orders has a payment, so none is a duplicate"
    return None


def outside_razorpay(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """Nothing in this batch can account for this credit.

    A learned pattern says money with this description has never been a
    settlement. That is history, and the verifier cannot check history -
    so it checks what it can: that no settlement's UTR is readable in the
    text, and that no settlement's own formula adds up to this amount. If
    either of those is false, the credit might well be a settlement and
    the label is refused.

    The settlement formula is written out again here rather than imported
    from the match engine, on purpose: the gate shares no code with the
    thing it is checking.
    """
    credit = _first(reason, facts, "bank_credit")
    if credit is None:
        return "no bank credit was named"
    amount = credit.field("amount")

    squashed = re.sub(r"[^A-Z0-9]", "", str(credit.key("narration") or "").upper())
    ref = str(credit.key("ref_no") or "")

    nets: dict[str, int] = {}
    for fact in facts.values():
        if fact.source != "recon":
            continue
        settlement_id = fact.key("settlement_id")
        if not settlement_id:
            continue
        utr = str(fact.key("settlement_utr") or "")
        if utr and (utr in squashed or utr == ref):
            return f"{utr} is readable on this credit, so {settlement_id} may be it"
        if int(fact.key("on_hold") or 0):
            continue
        if fact.kind == "recon_payment":
            effect = fact.field("amount") - fact.field("fee") - fact.field("tax")
        elif fact.kind in ("recon_refund", "recon_transfer"):
            effect = -fact.field("amount")
        else:
            effect = fact.field("credit") - fact.field("debit")
        nets[str(settlement_id)] = nets.get(str(settlement_id), 0) + effect

    same = sorted(sid for sid, net in nets.items() if net == amount)
    if same:
        return (
            f"{', '.join(same)} adds up to exactly {amount} paise, so this "
            "credit may be a settlement after all"
        )
    return None


def rounding(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """A paisa, and only a paisa.

    The residual itself is checked by check 2, which is where the
    arithmetic lives. This check only refuses a rounding claim that is
    too big to be rounding.
    """
    claimed = abs(int(reason.get("paise", 0)))
    if claimed == 0:
        return "a rounding difference of nothing is not a reason"
    if claimed > 1:
        return f"{claimed} paise is too much to be a rounding difference"
    return None


def holiday_delay(reason: dict, facts: dict[str, Fact], card: RateCard) -> str | None:
    """The credit really is late, and the bank really was shut."""
    credit = _first(reason, facts, "bank_credit")
    row = _first(reason, facts, "recon_payment")
    if credit is None:
        return "no bank credit was named"
    if row is None:
        return "no settled payment row was named, so no due date can be worked out"
    payment = _payment_of(row, facts)
    captured: date | None = (payment.occurred_on if payment else None) or row.occurred_on
    if captured is None or credit.occurred_on is None:
        return "one of these rows has no date"
    cal = _calendar()
    due = cal.add_working_days(captured, 2)
    if credit.occurred_on <= due:
        return (
            f"the credit was due on {due} and landed on {credit.occurred_on}, "
            "which is not late"
        )
    day = due
    while day < credit.occurred_on:
        if cal.why_closed(day):
            return None
        day = day + timedelta(days=1)
    return "the bank was open every day between the due date and the credit"


def narration_garbled(
    reason: dict, facts: dict[str, Fact], card: RateCard
) -> str | None:
    """The bank text, as written, really does not carry the reference.

    CloseProof may still have recovered the UTR by stripping punctuation,
    and that is worth telling the shop about rather than hiding: the
    check is on the text as the bank sent it.
    """
    credit = _first(reason, facts, "bank_credit")
    row = _first(reason, facts, "recon_payment", "recon_refund", "recon_adjustment")
    if credit is None:
        return "no bank credit was named"
    if row is None:
        return "no settlement row was named, so there is no reference to look for"
    utr = str(row.key("settlement_utr") or "")
    if not utr:
        return f"{row.key('entity_id')} carries no UTR"
    narration = str(credit.key("narration") or "").upper()
    if utr in narration or utr == str(credit.key("ref_no") or ""):
        return f"the bank text does carry {utr}, so it is not garbled"
    return None


# Every code the pipeline may cite needs an entry here. A code without
# one is refused by check 5, which is the point: the verifier does not
# accept a reason it cannot test.
CHECKS: dict[str, Check] = {
    "ADJUSTMENT": adjustment,
    "CAPTURE_DIFFERS_FROM_ORDER": capture_differs_from_order,
    "CROSS_PERIOD_REFUND": cross_period_refund,
    "DISPUTE_LOST_DEBIT": dispute_lost_debit,
    "DUPLICATE_ORDER": duplicate_order,
    "FEE_ON_REFUND": fee_on_refund,
    "FEE_RATE_MISMATCH": fee_rate_mismatch,
    "GST_ON_EXEMPT_CARD": gst_on_exempt_card,
    "HOLIDAY_DELAY": holiday_delay,
    "NARRATION_GARBLED": narration_garbled,
    "ON_HOLD_DEFERRED": on_hold_deferred,
    "ORPHAN_PAYMENT": orphan_payment,
    "OUTSIDE_RAZORPAY": outside_razorpay,
    "PARTIAL_REFUND": partial_refund,
    "ROUNDING": rounding,
}
