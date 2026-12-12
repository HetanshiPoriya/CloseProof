"""Row objects for the five input files, plus the answer-key records.

Every money field is an integer number of paise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

# ---------------------------------------------------------------- orders.csv

ORDER_COLUMNS = ["order_id", "receipt", "created_at", "amount_paise", "status"]


@dataclass
class Order:
    order_id: str
    receipt: str
    created_at: datetime
    amount_paise: int
    status: str = "paid"  # created | paid | partially_refunded | refunded
    # bookkeeping, never written to CSV
    is_duplicate_of: str | None = None


# -------------------------------------------------------------- payments.csv

PAYMENT_COLUMNS = [
    "payment_id",
    "order_id",
    "amount_paise",
    "method",
    "card_type",
    "card_network",
    "international",
    "captured_at",
]


@dataclass
class Payment:
    payment_id: str
    order_id: str | None
    amount_paise: int
    method: str                   # upi | card | netbanking | wallet
    card_type: str | None         # debit | credit | prepaid | None
    card_network: str | None      # Visa | Mastercard | RuPay | Amex | None
    international: bool
    captured_at: datetime
    # bookkeeping, never written to CSV
    ledger_settlement_id: str | None = None   # batch the shop expects it in
    fee_paise: int = 0
    tax_paise: int = 0
    expected_fee_paise: int = 0
    expected_tax_paise: int = 0
    is_orphan: bool = False

    @property
    def net_paise(self) -> int:
        return self.amount_paise - self.fee_paise - self.tax_paise


# ------------------------------------------------- settlement_recon.csv

RECON_COLUMNS = [
    "entity_id",
    "type",
    "debit",
    "credit",
    "amount",
    "fee",
    "tax",
    "on_hold",
    "settled_at",
    "settlement_id",
    "settlement_utr",
    "payment_id",
    "order_id",
    "dispute_id",
]


@dataclass
class ReconRow:
    entity_id: str
    type: str                 # payment | refund | transfer | adjustment
    debit: int
    credit: int
    amount: int
    fee: int
    tax: int
    on_hold: int
    settled_at: date | None
    settlement_id: str
    settlement_utr: str
    payment_id: str | None = None
    order_id: str | None = None
    dispute_id: str | None = None

    @property
    def effect_paise(self) -> int:
        """What this row does to the bank credit. Held rows do nothing."""
        return 0 if self.on_hold else self.credit - self.debit


# -------------------------------------------------------- bank_statement.csv

BANK_COLUMNS = [
    "txn_date",
    "value_date",
    "narration",
    "ref_no",
    "credit_paise",
    "debit_paise",
]


@dataclass
class BankLine:
    txn_date: date
    value_date: date
    narration: str
    ref_no: str
    credit_paise: int
    debit_paise: int
    # bookkeeping, never written to CSV
    line_id: str = ""
    settlement_id: str | None = None


# ------------------------------------------------------------- settlements

@dataclass
class Settlement:
    settlement_id: str
    batch_date: date          # the sales day this batch covers
    settled_at: date          # when Razorpay paid it
    utr: str
    payment_ids: list[str] = field(default_factory=list)
    bank_line_id: str | None = None
    delay_days: int = 0

    @property
    def index(self) -> int:
        return int(self.settlement_id.split("_")[-1])


# ------------------------------------------------------------- answer key

@dataclass
class Injection:
    """One planted problem, as the answer key records it."""

    code: str
    settlement_id: str
    rows: list[str]
    paise: int                  # the headline figure the detective must name
    delta_paise: int            # effect on (bank credit - ledger expectation)
    note: str = ""
    extra: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        out = {
            "code": self.code,
            "rows": list(self.rows),
            "paise": self.paise,
            "delta_paise": self.delta_paise,
        }
        if self.note:
            out["note"] = self.note
        if self.extra:
            out["extra"] = self.extra
        return out


@dataclass
class Trap:
    """A decoy: data that tempts a lazy matcher into a wrong match."""

    kind: str
    rows: list[str]
    note: str = ""

    def to_json(self) -> dict:
        return {"kind": self.kind, "rows": list(self.rows), "note": self.note}
