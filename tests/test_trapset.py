"""The trap set: CloseProof must never answer when it cannot know."""

from __future__ import annotations

import json

import pytest

from eval.trapset import score_trapset
from generator.trapset import build


@pytest.fixture(scope="module")
def trapset(tmp_path_factory):
    out = tmp_path_factory.mktemp("trapset")
    batch = out / "batch"
    key = build(batch)
    score = score_trapset(batch, out_dir=out / "run")
    return key, score


def test_the_trap_set_is_built_the_same_way_every_time(tmp_path):
    first = build(tmp_path / "a")
    second = build(tmp_path / "b")
    assert json.dumps(first["decoys"]) == json.dumps(second["decoys"])
    for name in ("orders.csv", "payments.csv", "settlement_recon.csv", "bank_statement.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_every_decoy_is_honoured(trapset):
    _key, score = trapset
    failed = [d.to_json() for d in score.decoys if not d.honoured]
    assert failed == []
    assert score.score == 100.0


def test_the_trap_set_has_both_kinds_of_decoy(trapset):
    """Refusing everything would be easy and useless: some of these have a
    right answer, and it must be found."""
    _key, score = trapset
    expectations = {d.expect for d in score.decoys}
    assert expectations == {"no_match", "exact_match_only"}
    assert sum(1 for d in score.decoys if d.expect == "no_match") >= 3
    assert sum(1 for d in score.decoys if d.expect == "exact_match_only") >= 2


def test_no_certificate_is_rejected_on_the_trap_set(trapset):
    """Refusals here should come from the tiers declining to guess, not
    from the verifier turning down a bad proposal."""
    _key, score = trapset
    assert score.rejected == 0


def test_the_uniqueness_check_is_what_refuses_the_subset_decoy(trapset):
    _key, score = trapset
    subset = next(d for d in score.decoys if d.kind == "SUBSET_TWO_WAYS")
    assert subset.honoured
    assert "refused" in subset.what_happened


def test_decoys_are_described_for_a_human(trapset):
    key, score = trapset
    assert len(key["decoys"]) == len(score.decoys)
    for decoy in score.decoys:
        assert decoy.note.strip()
        assert decoy.kind
