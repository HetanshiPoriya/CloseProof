"""A read-only view of the facts, shaped for the leak generators.

Each leak asks simple questions - is this payment fully refunded, which
rows are on hold, what does the bank text say - and this is the only
place that knows how to answer them. The generators stay short enough to
read in one sitting, which is the point.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from common.bankcal import BankCalendar
from store.db import Fact, FactStore


@dataclass
class FactsView:
    store: FactStore
    cal: BankCalendar

    def __post_init__(self) -> None:
        self.facts: dict[str, Fact] = {f.fact_id: f for f in self.store.facts()}
        self.orders: dict[str, Fact] = {}
        self.payments: dict[str, Fact] = {}
        self.rows_by_settlement: dict[str, list[Fact]] = {}
        self.rows_by_payment: dict[str, list[Fact]] = {}
        self.refunds_by_payment: dict[str, list[Fact]] = {}
        self.payment_rows_by_payment: dict[str, list[Fact]] = {}
        self.bank_credits: list[Fact] = []

        for fact in self.facts.values():
            if fact.source == "order":
                self.orders[str(fact.key("order_id"))] = fact
            elif fact.source == "payment":
                self.payments[str(fact.key("payment_id"))] = fact
            elif fact.source == "recon":
                settlement_id = fact.key("settlement_id")
                if settlement_id:
                    self.rows_by_settlement.setdefault(
                        str(settlement_id), []
                    ).append(fact)
                payment_id = fact.key("payment_id")
                if payment_id:
                    self.rows_by_payment.setdefault(str(payment_id), []).append(fact)
                    if fact.kind == "recon_refund":
                        self.refunds_by_payment.setdefault(
                            str(payment_id), []
                        ).append(fact)
                    elif fact.kind == "recon_payment":
                        self.payment_rows_by_payment.setdefault(
                            str(payment_id), []
                        ).append(fact)
            elif fact.kind == "bank_credit":
                self.bank_credits.append(fact)

    # ------------------------------------------------------------- lookups

    def order_of(self, row: Fact) -> Fact | None:
        order_id = row.key("order_id")
        return self.orders.get(str(order_id)) if order_id else None

    def payment_of(self, row: Fact) -> Fact | None:
        payment_id = row.key("payment_id")
        return self.payments.get(str(payment_id)) if payment_id else None

    def is_held(self, row: Fact) -> bool:
        return bool(int(row.key("on_hold") or 0))

    def payment_row_for(self, payment_id: str) -> Fact | None:
        """The settled line for a payment, if there is exactly one."""
        rows = [r for r in self.payment_rows_by_payment.get(payment_id, []) if not self.is_held(r)]
        return rows[0] if len(rows) == 1 else None

    def refunds_for(self, payment_id: str) -> list[Fact]:
        return list(self.refunds_by_payment.get(payment_id, []))

    def refunded_paise(self, payment_id: str) -> int:
        return sum(r.field("amount") for r in self.refunds_for(payment_id))

    def is_fully_refunded(self, payment_id: str) -> bool:
        payment = self.payments.get(payment_id)
        if payment is None:
            return False
        return self.refunded_paise(payment_id) == payment.amount_paise

    def refund_date(self, row: Fact) -> str:
        return str(row.key("settled_at") or "")

    def rows_of(self, settlement_id: str) -> list[Fact]:
        return sorted(
            self.rows_by_settlement.get(settlement_id, []),
            key=lambda f: (f.kind, f.fact_id),
        )

    def settlement_of_row(self, row: Fact) -> str | None:
        settlement_id = row.key("settlement_id")
        return str(settlement_id) if settlement_id else None

    def settled_on(self, rows: list[Fact]) -> date | None:
        days = sorted({r.occurred_on for r in rows if r.occurred_on})
        return days[-1] if days else None

    def capture_dates(self, rows: list[Fact]) -> list[date]:
        out = []
        for row in rows:
            payment = self.payment_of(row)
            if payment is not None and payment.occurred_on:
                out.append(payment.occurred_on)
        return out

    def credit_for_settlement(self, settlement_id: str, matches: list[dict]) -> Fact | None:
        for match in matches:
            if match["left_fact"] == f"settlement:{settlement_id}":
                return self.facts.get(match["right_fact"])
        return None

    def narration_of(self, credit: Fact | None) -> str:
        return "" if credit is None else str(credit.key("narration") or "")

    def utr_of(self, rows: list[Fact]) -> str | None:
        for row in rows:
            utr = row.key("settlement_utr")
            if utr:
                return str(utr)
        return None
