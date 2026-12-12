"""Phase 1 is done when all 14 reason codes plant correctly."""

from __future__ import annotations

import pytest

from generator.chaos import REASON_CODES

from conftest import make_batch

EXPECTED_CODE_COUNT = 14


def test_there_are_exactly_fourteen_reason_codes():
    assert len(REASON_CODES) == EXPECTED_CODE_COUNT
    assert len(set(REASON_CODES)) == EXPECTED_CODE_COUNT


def test_every_code_is_planted_in_the_default_batch(answer_key):
    missing = [c for c in REASON_CODES if answer_key["planted_counts"][c] < 1]
    assert missing == []
    assert answer_key["unplanted_codes"] == []


@pytest.mark.parametrize("seed", [100, 101, 102, 103, 104])
@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_every_code_is_planted_on_the_reporting_seeds(tmp_path, seed, difficulty):
    batch = make_batch(
        tmp_path / f"{seed}-{difficulty}",
        seed=seed,
        n_orders=250,
        difficulty=difficulty,
    )
    assert batch.key["unplanted_codes"] == []
    counts = batch.key["planted_counts"]
    assert all(counts[code] >= 1 for code in REASON_CODES)


def test_small_batch_still_covers_every_code(tmp_path):
    """50 records meets the brief's minimum, and must still exercise
    every reason code."""
    batch = make_batch(tmp_path / "tiny", seed=100, n_orders=50)
    assert batch.key["unplanted_codes"] == []


def test_codes_in_the_key_are_the_registry_codes(answer_key):
    planted = {
        item["code"]
        for record in answer_key["bank_credits"].values()
        for item in record["planted"]
    }
    assert planted <= set(REASON_CODES)
    assert answer_key["reason_codes"] == list(REASON_CODES)
