"""An index over the facts, so the tiers can look things up by key.

A settlement is not a row in any file: it is the group of recon rows that
share a `settlement_id`. CloseProof names that group
`settlement:setl_0007` and proves it against the bank credit as a whole.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from store.db import Fact, FactStore


@dataclass
class SettlementGroup:
    settlement_id: str
    rows: list[Fact] = field(default_factory=list)

    @property
    def subject(self) -> str:
        return f"settlement:{self.settlement_id}"

    @property
    def paying_rows(self) -> list[Fact]:
        """Rows that move money now. A held row pays nothing."""
        return [r for r in self.rows if not int(r.key("on_hold") or 0)]

    @property
    def held_rows(self) -> list[Fact]:
        return [r for r in self.rows if int(r.key("on_hold") or 0)]

    @property
    def utrs(self) -> set[str]:
        return {
            str(r.key("settlement_utr"))
            for r in self.rows
            if r.key("settlement_utr")
        }

    @property
    def settled_at(self) -> date | None:
        dates = sorted(
            {r.occurred_on for r in self.paying_rows if r.occurred_on is not None}
        )
        return dates[-1] if dates else None

    def expected_credit_paise(self) -> int:
        """The settlement formula, applied to the rows we hold:

        payment - fee - tax +- adjustment - refund - transfer
        """
        total = 0
        for row in self.paying_rows:
            total += _row_effect(row)
        return total


def row_effect(row: Fact) -> int:
    """What one recon row does to the bank credit, signed."""
    return _row_effect(row)


def _row_effect(row: Fact) -> int:
    kind = row.kind
    if kind == "recon_payment":
        return row.field("amount") - row.field("fee") - row.field("tax")
    if kind == "recon_refund":
        return -row.field("amount")
    if kind == "recon_transfer":
        return -row.field("amount")
    # adjustment: a credit adds, a debit takes away
    if row.field("credit"):
        return row.field("credit")
    return -row.field("debit")


def terms_for(row: Fact):
    """The signed terms that represent one recon row in a certificate.

    Kept beside `_row_effect` on purpose: the two must agree, and a test
    checks that they do for every row of every batch.
    """
    from .certificate import Term

    if row.kind == "recon_payment":
        return [
            Term(row.fact_id, "amount", 1),
            Term(row.fact_id, "fee", -1),
            Term(row.fact_id, "tax", -1),
        ]
    if row.kind in ("recon_refund", "recon_transfer"):
        return [Term(row.fact_id, "amount", -1)]
    if row.field("credit"):
        return [Term(row.fact_id, "credit", 1)]
    return [Term(row.fact_id, "debit", -1)]


@dataclass
class FactIndex:
    orders: dict[str, Fact] = field(default_factory=dict)
    orders_by_receipt: dict[str, list[Fact]] = field(default_factory=dict)
    payments: dict[str, Fact] = field(default_factory=dict)
    payments_by_order: dict[str, list[Fact]] = field(default_factory=dict)
    recon: dict[str, Fact] = field(default_factory=dict)
    recon_by_payment: dict[str, list[Fact]] = field(default_factory=dict)
    settlements: dict[str, SettlementGroup] = field(default_factory=dict)
    bank_credits: list[Fact] = field(default_factory=list)
    bank_debits: list[Fact] = field(default_factory=list)
    # rows with no settlement_id: nothing in the files says which credit
    # they belong to, so only a subset sum can link them
    loose_rows: list[Fact] = field(default_factory=list)
    utr_to_settlements: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def build(cls, store: FactStore) -> "FactIndex":
        index = cls()
        for fact in store.facts(source="order"):
            index.orders[str(fact.key("order_id"))] = fact
            index.orders_by_receipt.setdefault(str(fact.key("receipt")), []).append(fact)
        for fact in store.facts(source="payment"):
            index.payments[str(fact.key("payment_id"))] = fact
            order_id = fact.key("order_id")
            if order_id:
                index.payments_by_order.setdefault(str(order_id), []).append(fact)
        for fact in store.facts(source="recon"):
            index.recon[str(fact.key("entity_id"))] = fact
            payment_id = fact.key("payment_id")
            if payment_id:
                index.recon_by_payment.setdefault(str(payment_id), []).append(fact)
            settlement_id = fact.key("settlement_id")
            if not settlement_id:
                index.loose_rows.append(fact)
                continue
            group = index.settlements.setdefault(
                str(settlement_id), SettlementGroup(str(settlement_id))
            )
            group.rows.append(fact)
            utr = fact.key("settlement_utr")
            if utr:
                index.utr_to_settlements.setdefault(str(utr), set()).add(
                    group.settlement_id
                )
        for fact in store.facts(source="bank"):
            if fact.kind == "bank_credit":
                index.bank_credits.append(fact)
            else:
                index.bank_debits.append(fact)
        return index

    @property
    def settlement_list(self) -> list[SettlementGroup]:
        return [self.settlements[k] for k in sorted(self.settlements)]

    def record_count(self) -> int:
        return (
            len(self.orders)
            + len(self.payments)
            + len(self.recon)
            + len(self.bank_credits)
            + len(self.bank_debits)
        )
