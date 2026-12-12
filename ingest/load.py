"""Load a batch's files into the fact store.

Every row becomes a fact with its source file, row number and a hash of
the row as it was read. Certificates point at facts by id; the verifier
re-reads the amounts itself and checks the hash still matches, so a row
that changed under us can never be used as proof.

The bank statement has no id column, as real statements do not. Line N in
file order is `BNK-000N`, which is also how the answer key names it.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path
from typing import Iterator

from pydantic import ValidationError

from store.db import FactStore, row_hash

from .schemas import BankRow, OrderRow, PaymentRow, ReconRow

INPUT_FILES = ("orders.csv", "payments.csv", "settlement_recon.csv", "bank_statement.csv")


@dataclass
class IngestReport:
    facts: int = 0
    by_kind: dict[str, int] = field(default_factory=dict)
    bad_rows: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "facts": self.facts,
            "by_kind": dict(sorted(self.by_kind.items())),
            "bad_rows": self.bad_rows,
        }


def _read(path: Path) -> Iterator[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        for row_no, row in enumerate(csv.DictReader(handle), start=1):
            yield row_no, row


def _midnight(value) -> datetime | None:
    if value is None:
        return None
    return datetime.combine(value, time.min)


def load_batch(store: FactStore, batch_dir: str | Path) -> IngestReport:
    batch = Path(batch_dir)
    missing = [name for name in INPUT_FILES if not (batch / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"{batch} is not a batch: missing {', '.join(missing)}"
        )

    report = IngestReport()
    facts: list[dict] = []

    def keep(fact: dict) -> None:
        facts.append(fact)
        report.by_kind[fact["kind"]] = report.by_kind.get(fact["kind"], 0) + 1

    def bad(file: str, row_no: int, error: ValidationError) -> None:
        report.bad_rows.append(
            {
                "file": file,
                "row_no": row_no,
                "errors": [
                    f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
                    for e in error.errors()
                ],
            }
        )

    # orders.csv -------------------------------------------------------------
    for row_no, raw in _read(batch / "orders.csv"):
        try:
            row = OrderRow(**raw)
        except ValidationError as error:
            bad("orders.csv", row_no, error)
            continue
        keep(
            {
                "fact_id": f"order:{row.order_id}",
                "source": "order",
                "file": "orders.csv",
                "row_no": row_no,
                "row_hash": row_hash(raw),
                "kind": "order",
                "amount_paise": row.amount_paise,
                "occurred_at": row.created_at,
                "fields": {"amount": row.amount_paise},
                "keys": {
                    "order_id": row.order_id,
                    "receipt": row.receipt,
                    "status": row.status,
                },
            }
        )

    # payments.csv -----------------------------------------------------------
    for row_no, raw in _read(batch / "payments.csv"):
        try:
            row = PaymentRow(**raw)
        except ValidationError as error:
            bad("payments.csv", row_no, error)
            continue
        keep(
            {
                "fact_id": f"payment:{row.payment_id}",
                "source": "payment",
                "file": "payments.csv",
                "row_no": row_no,
                "row_hash": row_hash(raw),
                "kind": "payment",
                "amount_paise": row.amount_paise,
                "occurred_at": row.captured_at,
                "fields": {"amount": row.amount_paise},
                "keys": {
                    "payment_id": row.payment_id,
                    "order_id": row.order_id,
                    "method": row.method,
                    "card_type": row.card_type,
                    "card_network": row.card_network,
                    "international": row.international,
                },
            }
        )

    # settlement_recon.csv ---------------------------------------------------
    for row_no, raw in _read(batch / "settlement_recon.csv"):
        try:
            row = ReconRow(**raw)
        except ValidationError as error:
            bad("settlement_recon.csv", row_no, error)
            continue
        net = row.amount - row.fee - row.tax
        keep(
            {
                "fact_id": f"recon:{row.entity_id}",
                "source": "recon",
                "file": "settlement_recon.csv",
                "row_no": row_no,
                "row_hash": row_hash(raw),
                "kind": f"recon_{row.type}",
                "amount_paise": row.amount,
                "occurred_at": _midnight(row.settled_at),
                "fields": {
                    "amount": row.amount,
                    "fee": row.fee,
                    "tax": row.tax,
                    "debit": row.debit,
                    "credit": row.credit,
                    "net": net,
                },
                "keys": {
                    "entity_id": row.entity_id,
                    "type": row.type,
                    "on_hold": row.on_hold,
                    "settlement_id": row.settlement_id,
                    "settlement_utr": row.settlement_utr,
                    "payment_id": row.payment_id,
                    "order_id": row.order_id,
                    "dispute_id": row.dispute_id,
                    "settled_at": None if row.settled_at is None else row.settled_at.isoformat(),
                },
            }
        )

    # bank_statement.csv -----------------------------------------------------
    for row_no, raw in _read(batch / "bank_statement.csv"):
        try:
            row = BankRow(**raw)
        except ValidationError as error:
            bad("bank_statement.csv", row_no, error)
            continue
        line_id = f"BNK-{row_no:04d}"
        is_credit = row.credit_paise > 0
        keep(
            {
                "fact_id": f"bank:{line_id}",
                "source": "bank",
                "file": "bank_statement.csv",
                "row_no": row_no,
                "row_hash": row_hash(raw),
                "kind": "bank_credit" if is_credit else "bank_debit",
                "amount_paise": row.credit_paise if is_credit else row.debit_paise,
                "occurred_at": _midnight(row.txn_date),
                "fields": {
                    "credit": row.credit_paise,
                    "debit": row.debit_paise,
                    "amount": row.credit_paise if is_credit else row.debit_paise,
                },
                "keys": {
                    "line_id": line_id,
                    "narration": row.narration,
                    "ref_no": row.ref_no,
                    "txn_date": None if row.txn_date is None else row.txn_date.isoformat(),
                    "value_date": None if row.value_date is None else row.value_date.isoformat(),
                },
            }
        )

    report.facts = store.add_facts(facts)
    return report
