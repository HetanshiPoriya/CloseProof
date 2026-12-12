"""Tier 1: exact keys.

Join on `order_id`, `payment_id` and `settlement_id`, and pull UTRs out of
bank text. This tier closes most records in milliseconds, and never
guesses: if a key points at two things, it says so and passes the case on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .certificate import (
    LINK_ORDER_PAYMENT,
    LINK_PAYMENT_SETTLEMENT,
    LINK_SETTLEMENT_BANK,
    CertIds,
    Leftover,
    Proposal,
    Term,
)
from .index import FactIndex, terms_for

TIER = "tier1"

# A bank reference is a long run of letters and digits. The Razorpay docs
# warn against relying on its format, so anything we pull out is only a
# candidate until it is found in the settlement report.
TOKEN = re.compile(r"[A-Z0-9]{10,}")
NOT_ALNUM = re.compile(r"[^A-Z0-9]")


@dataclass
class TierOutput:
    proposals: list[Proposal] = field(default_factory=list)
    leftovers: list[Leftover] = field(default_factory=list)
    matched_settlements: set[str] = field(default_factory=set)
    matched_bank_credits: set[str] = field(default_factory=set)
    matched_orders: set[str] = field(default_factory=set)
    matched_payments: set[str] = field(default_factory=set)

    def extend(self, other: "TierOutput") -> None:
        self.proposals.extend(other.proposals)
        self.leftovers.extend(other.leftovers)
        self.matched_settlements |= other.matched_settlements
        self.matched_bank_credits |= other.matched_bank_credits
        self.matched_orders |= other.matched_orders
        self.matched_payments |= other.matched_payments


def utr_candidates(narration: str, ref_no: str | None, known: set[str]) -> set[str]:
    """Which known UTRs this bank line mentions.

    Three ways, cheapest first: the reference column, whole tokens in the
    text, and the text with its punctuation removed, which is how a feed
    that split a UTR in half still gets read.
    """
    found: set[str] = set()
    if ref_no and ref_no in known:
        found.add(ref_no)
    text = (narration or "").upper()
    for token in TOKEN.findall(text):
        if token in known:
            found.add(token)
    squashed = NOT_ALNUM.sub("", text)
    if squashed:
        for utr in known:
            if utr in squashed:
                found.add(utr)
    return found


def run(index: FactIndex, ids: CertIds) -> TierOutput:
    out = TierOutput()
    _link_orders_to_payments(index, ids, out)
    _link_payments_to_settlement_lines(index, ids, out)
    _link_settlements_to_bank_credits(index, ids, out)
    return out


# ------------------------------------------------------- order <-> payment


def _link_orders_to_payments(index: FactIndex, ids: CertIds, out: TierOutput) -> None:
    for order_id in sorted(index.orders):
        order = index.orders[order_id]
        payments = index.payments_by_order.get(order_id, [])
        if not payments:
            twins = [
                o
                for o in index.orders_by_receipt.get(str(order.key("receipt")), [])
                if o.fact_id != order.fact_id
            ]
            if twins:
                out.leftovers.append(
                    Leftover(
                        kind="order_without_payment",
                        link=LINK_ORDER_PAYMENT,
                        rows=[order.fact_id] + [t.fact_id for t in twins],
                        gap_paise=order.amount_paise,
                        reason_code="DUPLICATE_ORDER",
                        status="DIAGNOSED",
                        note=(
                            f"{order_id} has no payment, and receipt "
                            f"{order.key('receipt')} is also on "
                            f"{', '.join(str(t.key('order_id')) for t in twins)}"
                        ),
                        candidates=[t.fact_id for t in twins],
                    )
                )
            else:
                out.leftovers.append(
                    Leftover(
                        kind="order_without_payment",
                        link=LINK_ORDER_PAYMENT,
                        rows=[order.fact_id],
                        gap_paise=order.amount_paise,
                        note=f"{order_id} has no payment against it",
                    )
                )
            continue
        if len(payments) > 1:
            out.leftovers.append(
                Leftover(
                    kind="order_with_many_payments",
                    link=LINK_ORDER_PAYMENT,
                    rows=[order.fact_id] + [p.fact_id for p in payments],
                    gap_paise=order.amount_paise
                    - sum(p.amount_paise for p in payments),
                    status="AMBIGUOUS",
                    reason_code="AMBIGUOUS",
                    note=f"{order_id} has {len(payments)} payments against it",
                    candidates=[p.fact_id for p in payments],
                )
            )
            continue

        payment = payments[0]
        if payment.amount_paise != order.amount_paise:
            out.leftovers.append(
                Leftover(
                    kind="order_amount_differs",
                    link=LINK_ORDER_PAYMENT,
                    rows=[order.fact_id, payment.fact_id],
                    gap_paise=order.amount_paise - payment.amount_paise,
                    note=(
                        f"{order_id} is {order.amount_paise} paise but "
                        f"{payment.key('payment_id')} captured "
                        f"{payment.amount_paise}"
                    ),
                )
            )
            continue

        out.proposals.append(
            Proposal(
                cert_id=ids.next(),
                claim=f"payment {payment.key('payment_id')} pays order {order_id}",
                link=LINK_ORDER_PAYMENT,
                target_fact=order.fact_id,
                terms=[Term(payment.fact_id, "amount", 1)],
                proposed_by="tier1_keys",
                tier=TIER,
                left_fact=order.fact_id,
                right_fact=payment.fact_id,
                detail="joined on order_id",
            )
        )
        out.matched_orders.add(order.fact_id)
        out.matched_payments.add(payment.fact_id)


# ------------------------------------------- payment <-> settlement line


def _link_payments_to_settlement_lines(
    index: FactIndex, ids: CertIds, out: TierOutput
) -> None:
    for payment_id in sorted(index.payments):
        payment = index.payments[payment_id]
        rows = [
            row
            for row in index.recon_by_payment.get(payment_id, [])
            if row.kind == "recon_payment" and not int(row.key("on_hold") or 0)
        ]
        if not rows:
            held = [
                row
                for row in index.recon_by_payment.get(payment_id, [])
                if int(row.key("on_hold") or 0)
            ]
            out.leftovers.append(
                Leftover(
                    kind="payment_not_settled",
                    link=LINK_PAYMENT_SETTLEMENT,
                    rows=[payment.fact_id] + [h.fact_id for h in held],
                    gap_paise=payment.amount_paise,
                    note=(
                        f"{payment_id} has no settled line"
                        + (" (it is on hold)" if held else "")
                    ),
                )
            )
            continue
        if len(rows) > 1:
            out.leftovers.append(
                Leftover(
                    kind="payment_settled_twice",
                    link=LINK_PAYMENT_SETTLEMENT,
                    rows=[payment.fact_id] + [r.fact_id for r in rows],
                    gap_paise=sum(r.field("amount") for r in rows)
                    - payment.amount_paise,
                    status="AMBIGUOUS",
                    reason_code="AMBIGUOUS",
                    note=f"{payment_id} appears on {len(rows)} settled lines",
                    candidates=[r.fact_id for r in rows],
                )
            )
            continue

        row = rows[0]
        if row.field("amount") != payment.amount_paise:
            out.leftovers.append(
                Leftover(
                    kind="settled_amount_differs",
                    link=LINK_PAYMENT_SETTLEMENT,
                    rows=[payment.fact_id, row.fact_id],
                    gap_paise=payment.amount_paise - row.field("amount"),
                    note=(
                        f"{payment_id} is {payment.amount_paise} paise but its "
                        f"settled line says {row.field('amount')}"
                    ),
                )
            )
            continue

        out.proposals.append(
            Proposal(
                cert_id=ids.next(),
                claim=(
                    f"settlement line {row.key('entity_id')} in "
                    f"{row.key('settlement_id')} is payment {payment_id}"
                ),
                link=LINK_PAYMENT_SETTLEMENT,
                target_fact=payment.fact_id,
                terms=[Term(row.fact_id, "amount", 1)],
                proposed_by="tier1_keys",
                tier=TIER,
                left_fact=payment.fact_id,
                right_fact=row.fact_id,
                detail="joined on payment_id",
            )
        )


# ------------------------------------------ settlement <-> bank credit


def _link_settlements_to_bank_credits(
    index: FactIndex, ids: CertIds, out: TierOutput
) -> None:
    known = set(index.utr_to_settlements)
    for credit in index.bank_credits:
        found = utr_candidates(
            str(credit.key("narration") or ""), credit.key("ref_no"), known
        )
        settlement_ids = sorted(
            {s for utr in found for s in index.utr_to_settlements[utr]}
        )
        if len(settlement_ids) != 1:
            if settlement_ids:
                out.leftovers.append(
                    Leftover(
                        kind="bank_credit_utr_ambiguous",
                        link=LINK_SETTLEMENT_BANK,
                        rows=[credit.fact_id],
                        gap_paise=credit.amount_paise,
                        status="AMBIGUOUS",
                        reason_code="AMBIGUOUS",
                        note=(
                            f"{credit.key('line_id')} mentions "
                            f"{len(settlement_ids)} settlements"
                        ),
                        candidates=settlement_ids,
                    )
                )
            continue

        group = index.settlements[settlement_ids[0]]
        if group.settlement_id in out.matched_settlements:
            continue
        expected = group.expected_credit_paise()
        if expected != credit.amount_paise:
            out.leftovers.append(
                Leftover(
                    kind="settlement_does_not_balance",
                    link=LINK_SETTLEMENT_BANK,
                    rows=[credit.fact_id] + [r.fact_id for r in group.paying_rows],
                    gap_paise=expected - credit.amount_paise,
                    note=(
                        f"{group.settlement_id} should pay {expected} paise by the "
                        f"settlement formula, but {credit.key('line_id')} credits "
                        f"{credit.amount_paise}"
                    ),
                    candidates=[group.subject],
                )
            )
            continue

        terms: list[Term] = []
        for row in group.paying_rows:
            terms.extend(terms_for(row))
        out.proposals.append(
            Proposal(
                cert_id=ids.next(),
                claim=(
                    f"bank credit {credit.key('line_id')} is settlement "
                    f"{group.settlement_id}"
                ),
                link=LINK_SETTLEMENT_BANK,
                target_fact=credit.fact_id,
                terms=terms,
                proposed_by="tier1_keys",
                tier=TIER,
                left_fact=group.subject,
                right_fact=credit.fact_id,
                detail=f"UTR {sorted(found)[0]} read from the bank text",
            )
        )
        out.matched_settlements.add(group.settlement_id)
        out.matched_bank_credits.add(credit.fact_id)
