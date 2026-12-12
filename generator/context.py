"""The shared state every generation step reads and writes.

One `random.Random`, seeded once, drives every choice. Steps always run
in the same order, so one seed always gives the same files.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date

from .bankcal import BankCalendar
from .config import GenConfig
from .ids import IdFactory
from .models import (
    BankLine,
    Injection,
    Order,
    Payment,
    ReconRow,
    Settlement,
    Trap,
)
from .rate_card import RateCard


@dataclass
class BankTweak:
    """What chaos wants done to a settlement's bank credit."""

    delay_days: int = 0
    delay_reason: str = ""
    garble: bool = False
    rounding_paise: int = 0


@dataclass
class GenContext:
    cfg: GenConfig
    rng: random.Random
    ids: IdFactory
    cal: BankCalendar
    rate_card: RateCard

    orders: dict[str, Order] = field(default_factory=dict)
    payments: dict[str, Payment] = field(default_factory=dict)
    recon: list[ReconRow] = field(default_factory=list)
    bank: list[BankLine] = field(default_factory=list)
    settlements: dict[str, Settlement] = field(default_factory=dict)

    # order_id -> settlement the phantom (duplicate) order is expected in
    phantom_orders: dict[str, str] = field(default_factory=dict)
    bank_tweaks: dict[str, BankTweak] = field(default_factory=dict)

    # kind -> set of ids already used by some chaos, so two problems never
    # fight over the same row
    flags: dict[str, set[str]] = field(default_factory=dict)

    injections: list[Injection] = field(default_factory=list)
    traps: list[Trap] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    # ---------------------------------------------------------------- build

    @classmethod
    def build(cls, cfg: GenConfig) -> "GenContext":
        return cls(
            cfg=cfg,
            rng=random.Random(cfg.seed),
            ids=IdFactory(),
            cal=BankCalendar.load(cfg.holidays_path) if cfg.holidays_path
            else BankCalendar.load(),
            rate_card=RateCard.load(cfg.rate_card_path) if cfg.rate_card_path
            else RateCard.load(),
        )

    # -------------------------------------------------------------- helpers

    def settlement_list(self) -> list[Settlement]:
        """Settlements in a fixed order: by id."""
        return [self.settlements[k] for k in sorted(self.settlements)]

    def tweak(self, settlement_id: str) -> BankTweak:
        return self.bank_tweaks.setdefault(settlement_id, BankTweak())

    def rows_of(self, settlement_id: str) -> list[ReconRow]:
        return [r for r in self.recon if r.settlement_id == settlement_id]

    def payment_rows_of(self, settlement_id: str) -> list[ReconRow]:
        return [
            r
            for r in self.rows_of(settlement_id)
            if r.type == "payment" and not r.on_hold
        ]

    def attributed_payments(self, settlement_id: str) -> list[Payment]:
        """Payments the shop expects to be paid for in this settlement."""
        return [
            self.payments[pid]
            for pid in sorted(self.payments)
            if self.payments[pid].ledger_settlement_id == settlement_id
        ]

    def credit_paise(self, settlement_id: str) -> int:
        """The net amount Razorpay pays for this settlement, from the recon rows."""
        return sum(r.effect_paise for r in self.rows_of(settlement_id))

    def ledger_expected_paise(self, settlement_id: str) -> int:
        """What the shop's own books expect to receive for this batch."""
        total = 0
        for p in self.attributed_payments(settlement_id):
            if p.order_id and p.order_id in self.orders:
                total += self.orders[p.order_id].amount_paise
        for order_id, sid in sorted(self.phantom_orders.items()):
            if sid == settlement_id:
                total += self.orders[order_id].amount_paise
        return total

    def claim(self, kind: str, key: str) -> bool:
        """Claim a row for one chaos type. False if someone already has it."""
        taken = self.flags.setdefault(kind, set())
        if key in taken:
            return False
        taken.add(key)
        return True

    def is_claimed(self, kind: str, key: str) -> bool:
        return key in self.flags.get(kind, ())

    def add_recon_row(self, row: ReconRow) -> ReconRow:
        self.recon.append(row)
        return row

    def record(self, injection: Injection) -> Injection:
        self.injections.append(injection)
        return injection

    def record_trap(self, trap: Trap) -> Trap:
        self.traps.append(trap)
        return trap

    def repricing(self, payment: Payment, on: date | None = None):
        """What the rate card says this payment should cost."""
        return self.rate_card.quote(
            method=payment.method,
            amount_paise=payment.amount_paise,
            on=on or payment.captured_at.date(),
            card_type=payment.card_type,
            international=payment.international,
        )
