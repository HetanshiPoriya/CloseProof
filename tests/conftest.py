from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from generator.config import GenConfig
from generator.generate import generate


@dataclass
class Batch:
    """One generated batch, read back from disk the way the rest of
    CloseProof will read it."""

    out: Path
    key: dict
    manifest: dict

    def rows(self, name: str) -> list[dict]:
        with (self.out / name).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    @property
    def orders(self) -> list[dict]:
        return self.rows("orders.csv")

    @property
    def payments(self) -> list[dict]:
        return self.rows("payments.csv")

    @property
    def recon(self) -> list[dict]:
        return self.rows("settlement_recon.csv")

    @property
    def bank(self) -> list[dict]:
        return self.rows("bank_statement.csv")


def make_batch(out: Path, **overrides) -> Batch:
    cfg = GenConfig(out_dir=out, **overrides)
    _, key, manifest = generate(cfg)
    return Batch(out=out, key=key, manifest=manifest)


@pytest.fixture(scope="session")
def batch(tmp_path_factory) -> Batch:
    return make_batch(tmp_path_factory.mktemp("seed100"), seed=100, n_orders=500)


@pytest.fixture(scope="session")
def hard_batch(tmp_path_factory) -> Batch:
    return make_batch(
        tmp_path_factory.mktemp("seed101_hard"),
        seed=101,
        n_orders=300,
        difficulty="hard",
    )


@pytest.fixture(scope="session")
def answer_key(batch: Batch) -> dict:
    return json.loads((batch.out / "answer_key.json").read_text(encoding="utf-8"))
