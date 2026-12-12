"""Reading the answer key, and translating its row names into fact ids.

The answer key names rows the way the generator does (`pay_0101`,
`setl_0007`, `BNK-0007`). The fact store names them by source
(`payment:pay_0101`, `recon:pay_0101`). This module is the only place
that knows both.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path


def fact_ids_for(row: str) -> set[str]:
    """Every fact id a planted row name could mean."""
    if row.startswith("order_"):
        return {f"order:{row}", row}
    if row.startswith("pay_"):
        return {f"payment:{row}", f"recon:{row}", row}
    if row.startswith(("rfnd_", "adj_", "dspt_")):
        return {f"recon:{row}", row}
    if row.startswith("setl_"):
        return {f"settlement:{row}", row}
    if row.startswith("BNK-"):
        return {f"bank:{row}", row}
    return {row}


@dataclass
class Truth:
    """What really happened, as only the evaluation script may know."""

    seed: int
    settlement_of_credit: dict[str, str] = field(default_factory=dict)
    non_razorpay_credits: set[str] = field(default_factory=set)
    planted: list[dict] = field(default_factory=list)
    traps: list[dict] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    loose_members: dict[str, set[str]] = field(default_factory=dict)
    order_of_payment: dict[str, str] = field(default_factory=dict)
    payment_of_recon_row: dict[str, str] = field(default_factory=dict)
    settled_payments: set[str] = field(default_factory=set)
    # every fact that belongs to a settlement, so a problem the answer key
    # pins on a batch can be recognised wherever in that batch it is named
    facts_of_settlement: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, batch_dir: str | Path) -> "Truth":
        batch = Path(batch_dir)
        key = json.loads((batch / "answer_key.json").read_text(encoding="utf-8"))

        truth = cls(
            seed=key["seed"],
            settlement_of_credit={
                f"bank:{bank_id}": record["settlement_id"]
                for bank_id, record in key["bank_credits"].items()
            },
            non_razorpay_credits={
                f"bank:{line_id}" for line_id in key["non_razorpay_bank_lines"]
            },
            planted=[
                dict(item, settlement_id=record["settlement_id"])
                for record in key["bank_credits"].values()
                for item in record["planted"]
            ]
            + [
                dict(item, settlement_id=record["settlement_id"])
                for record in key["settlements_without_credit"].values()
                for item in record["planted"]
            ],
            traps=key["trap_details"],
            orphans=key["orphans"],
            totals=key["totals"],
        )

        for bank_id, record in (key.get("loose_bank_credits") or {}).items():
            truth.loose_members[f"bank:{bank_id}"] = {
                f"recon:{entity}" for entity in record["members"]
            }

        # The order a payment really belongs to, and the settlement line a
        # payment really appears on, both come from the input files: no
        # answer key needed for the first two links.
        with (batch / "payments.csv").open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["order_id"]:
                    truth.order_of_payment[f"payment:{row['payment_id']}"] = (
                        f"order:{row['order_id']}"
                    )
        for bank_id, record in key["bank_credits"].items():
            truth.facts_of_settlement.setdefault(
                record["settlement_id"], set()
            ).add(f"bank:{bank_id}")
        with (batch / "settlement_recon.csv").open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["settlement_id"]:
                    truth.facts_of_settlement.setdefault(
                        row["settlement_id"], set()
                    ).add(f"recon:{row['entity_id']}")
                if row["type"] != "payment" or not row["payment_id"]:
                    continue
                truth.payment_of_recon_row[f"recon:{row['entity_id']}"] = (
                    f"payment:{row['payment_id']}"
                )
                if not int(row["on_hold"]):
                    truth.settled_payments.add(f"payment:{row['payment_id']}")
        return truth

    @property
    def true_credits(self) -> int:
        return len(self.settlement_of_credit)

    def planted_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.planted:
            counts[item["code"]] = counts.get(item["code"], 0) + 1
        return dict(sorted(counts.items()))
