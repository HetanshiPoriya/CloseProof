"""One seed, one set of files. Anyone can reproduce our numbers."""

from __future__ import annotations

import hashlib
from pathlib import Path

from generator.writers import FILES

from conftest import make_batch

INPUT_FILES = [f for f in FILES]


def _hashes(out: Path) -> dict[str, str]:
    return {
        name: hashlib.sha256((out / name).read_bytes()).hexdigest()
        for name in INPUT_FILES
    }


def test_same_seed_gives_byte_identical_files(tmp_path):
    first = make_batch(tmp_path / "a", seed=7, n_orders=200)
    second = make_batch(tmp_path / "b", seed=7, n_orders=200)
    assert _hashes(first.out) == _hashes(second.out)


def test_manifest_records_those_hashes(tmp_path):
    batch = make_batch(tmp_path / "m", seed=7, n_orders=200)
    recorded = {
        name: entry["sha256"] for name, entry in batch.manifest["files"].items()
    }
    assert recorded == _hashes(batch.out)


def test_a_different_seed_gives_different_data(tmp_path):
    first = make_batch(tmp_path / "s7", seed=7, n_orders=200)
    second = make_batch(tmp_path / "s8", seed=8, n_orders=200)
    changed = [
        name
        for name in INPUT_FILES
        if _hashes(first.out)[name] != _hashes(second.out)[name]
    ]
    assert "orders.csv" in changed
    assert "bank_statement.csv" in changed
    assert "answer_key.json" in changed
    assert "rate_card.yaml" not in changed  # config, not data


def test_difficulty_changes_the_number_of_problems(tmp_path):
    easy = make_batch(tmp_path / "easy", seed=11, n_orders=300, difficulty="easy")
    hard = make_batch(tmp_path / "hard", seed=11, n_orders=300, difficulty="hard")
    assert (
        hard.key["totals"]["planted_problems"]
        > easy.key["totals"]["planted_problems"]
    )
