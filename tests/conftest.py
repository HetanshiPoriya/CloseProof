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


# ----------------------------------------------------------- phase 2 fixtures


@dataclass
class Reconciled:
    """A batch that has been through the whole pipeline."""

    batch: Batch
    report: object
    store: object
    queue: object
    journal: list
    out: Path

    @property
    def matches(self) -> list[dict]:
        return self.store.matches()

    @property
    def certificates(self) -> list[dict]:
        return self.store.certificates()

    def accepted(self, link: str | None = None) -> list[dict]:
        return [
            c
            for c in self.store.certificates(verdict="ACCEPTED")
            if link is None or c["link"] == link
        ]


def reconcile_batch(batch: Batch, tmp: Path) -> Reconciled:
    from run import reconcile

    out = tmp / "out"
    report, store, queue, journal = reconcile(
        batch.out, db_url=f"sqlite+pysqlite:///{(tmp / 'facts.db').as_posix()}", out_dir=out
    )
    return Reconciled(batch=batch, report=report, store=store, queue=queue, journal=journal, out=out)


@pytest.fixture(scope="session")
def small_batch(tmp_path_factory) -> Batch:
    """A small batch, so the pipeline tests stay quick."""
    return make_batch(tmp_path_factory.mktemp("small"), seed=5, n_orders=120, days=30)


@pytest.fixture(scope="session")
def run(small_batch: Batch, tmp_path_factory) -> Reconciled:
    return reconcile_batch(small_batch, tmp_path_factory.mktemp("run"))


@pytest.fixture(scope="session")
def loaded(small_batch: Batch):
    """Just the fact store, loaded, with no matching done."""
    from ingest import load_batch
    from store import open_store

    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    load_batch(store, small_batch.out)
    return store
