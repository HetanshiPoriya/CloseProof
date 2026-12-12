"""Step 6: write the files.

Writing is deliberately dull: fixed column order, fixed row order, LF
line endings and integers for money. Two runs of the same seed must
produce byte-identical files, on any machine.
"""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from .context import GenContext
from .models import (
    BANK_COLUMNS,
    ORDER_COLUMNS,
    PAYMENT_COLUMNS,
    RECON_COLUMNS,
)
from .money import paise_csv

TYPE_ORDER = {"payment": 0, "refund": 1, "adjustment": 2, "transfer": 3}

FILES = (
    "orders.csv",
    "payments.csv",
    "settlement_recon.csv",
    "bank_statement.csv",
    "rate_card.yaml",
    "answer_key.json",
)


def _dt(value: datetime | None) -> str:
    return "" if value is None else value.strftime("%Y-%m-%dT%H:%M:%S")


def _d(value: date | None) -> str:
    return "" if value is None else value.isoformat()


def _b(value: bool) -> str:
    return "true" if value else "false"


def _s(value: object) -> str:
    return "" if value is None else str(value)


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=columns, lineterminator="\n", extrasaction="raise"
        )
        writer.writeheader()
        writer.writerows(rows)


def write_orders(ctx: GenContext, out: Path) -> None:
    rows = [
        {
            "order_id": order.order_id,
            "receipt": order.receipt,
            "created_at": _dt(order.created_at),
            "amount_paise": paise_csv(order.amount_paise),
            "status": order.status,
        }
        for order in sorted(ctx.orders.values(), key=lambda o: o.order_id)
    ]
    _write_csv(out / "orders.csv", ORDER_COLUMNS, rows)


def write_payments(ctx: GenContext, out: Path) -> None:
    rows = [
        {
            "payment_id": p.payment_id,
            "order_id": _s(p.order_id),
            "amount_paise": paise_csv(p.amount_paise),
            "method": p.method,
            "card_type": _s(p.card_type),
            "card_network": _s(p.card_network),
            "international": _b(p.international),
            "captured_at": _dt(p.captured_at),
        }
        for p in sorted(ctx.payments.values(), key=lambda p: p.payment_id)
    ]
    _write_csv(out / "payments.csv", PAYMENT_COLUMNS, rows)


def write_recon(ctx: GenContext, out: Path) -> None:
    ordered = sorted(
        ctx.recon,
        key=lambda r: (r.settlement_id, TYPE_ORDER.get(r.type, 9), r.entity_id),
    )
    rows = [
        {
            "entity_id": r.entity_id,
            "type": r.type,
            "debit": paise_csv(r.debit),
            "credit": paise_csv(r.credit),
            "amount": paise_csv(r.amount),
            "fee": paise_csv(r.fee),
            "tax": paise_csv(r.tax),
            "on_hold": str(int(r.on_hold)),
            "settled_at": _d(r.settled_at),
            "settlement_id": r.settlement_id,
            "settlement_utr": r.settlement_utr,
            "payment_id": _s(r.payment_id),
            "order_id": _s(r.order_id),
            "dispute_id": _s(r.dispute_id),
        }
        for r in ordered
    ]
    _write_csv(out / "settlement_recon.csv", RECON_COLUMNS, rows)


def write_bank(ctx: GenContext, out: Path) -> None:
    rows = [
        {
            "txn_date": _d(line.txn_date),
            "value_date": _d(line.value_date),
            "narration": line.narration,
            "ref_no": line.ref_no,
            "credit_paise": paise_csv(line.credit_paise),
            "debit_paise": paise_csv(line.debit_paise),
        }
        for line in ctx.bank
    ]
    _write_csv(out / "bank_statement.csv", BANK_COLUMNS, rows)


def write_rate_card(ctx: GenContext, out: Path) -> None:
    (out / "rate_card.yaml").write_text(ctx.rate_card.source_text, encoding="utf-8")


def write_answer_key(key: dict, out: Path) -> None:
    text = json.dumps(key, indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    (out / "answer_key.json").write_text(text, encoding="utf-8", newline="\n")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_manifest(ctx: GenContext, out: Path) -> dict:
    """Hashes of every file, so "same seed, same files" can be checked."""
    manifest = {
        "seed": ctx.cfg.seed,
        "config": ctx.cfg.to_json(),
        "files": {
            name: {
                "sha256": sha256_of(out / name),
                "bytes": (out / name).stat().st_size,
            }
            for name in FILES
            if (out / name).exists()
        },
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def write_all(ctx: GenContext, key: dict) -> dict:
    out = ctx.cfg.out_dir
    out.mkdir(parents=True, exist_ok=True)
    write_orders(ctx, out)
    write_payments(ctx, out)
    write_recon(ctx, out)
    write_bank(ctx, out)
    write_rate_card(ctx, out)
    write_answer_key(key, out)
    return write_manifest(ctx, out)
