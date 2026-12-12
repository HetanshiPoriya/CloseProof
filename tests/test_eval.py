"""Scoring: the numbers CloseProof reports about itself."""

from __future__ import annotations

import pytest

from eval.score import score_batch
from eval.truth import Truth, fact_ids_for


@pytest.fixture(scope="module")
def scored(small_batch, tmp_path_factory):
    return score_batch(small_batch.out, out_dir=tmp_path_factory.mktemp("scored"))


def test_row_names_map_to_fact_ids():
    assert "payment:pay_0001" in fact_ids_for("pay_0001")
    assert "recon:pay_0001" in fact_ids_for("pay_0001")
    assert fact_ids_for("setl_0007") == {"settlement:setl_0007", "setl_0007"}
    assert fact_ids_for("BNK-0007") == {"bank:BNK-0007", "BNK-0007"}


def test_the_headline_number_is_zero_wrong_matches(scored):
    assert scored.wrong_matches == 0
    for link in scored.links.values():
        assert link.wrong == 0, link.wrong_detail


def test_no_certificate_was_rejected(scored):
    assert scored.rejected == 0


def test_the_match_rate_is_high_and_honest(scored):
    assert scored.match_rate > 80
    link = scored.links["settlement->bank_credit"]
    assert link.correct == link.certified
    assert link.certified <= link.truth


def test_every_trap_is_survived(scored):
    assert scored.traps > 0
    assert scored.trap_score == 100


def test_every_unknown_is_explained_by_the_answer_key(scored):
    """Each honest unknown is either a credit that is genuinely not a
    Razorpay settlement, or a planted problem phase 2 does not yet
    diagnose. Neither is a wrong match."""
    for unknown in scored.unknowns:
        assert unknown["expected"] != "no planted problem on these rows", unknown


def test_the_codes_phase_two_can_prove_are_all_found(scored):
    provable = (
        "ORPHAN_PAYMENT",
        "DUPLICATE_ORDER",
        "CAPTURE_DIFFERS_FROM_ORDER",
        "FEE_RATE_MISMATCH",
        "GST_ON_EXEMPT_CARD",
    )
    for code in provable:
        counts = scored.diagnosis[code]
        assert counts["diagnosed"] == counts["planted"], (code, counts)


def test_no_reason_code_is_ever_wrongly_named(scored):
    for code, counts in scored.diagnosis.items():
        assert counts["wrongly_named"] == 0, (code, counts)


def test_the_truth_is_read_from_the_answer_key(small_batch):
    truth = Truth.load(small_batch.out)
    assert truth.true_credits > 0
    assert truth.planted
    assert truth.order_of_payment
    assert truth.settled_payments


def test_the_score_serialises_for_the_results_file(scored):
    data = scored.to_json()
    assert data["system"] == "closeproof_tier12"
    assert data["wrong_matches"] == 0
    assert data["links"]["settlement->bank_credit"]["match_rate"] == scored.match_rate
    assert data["unknown_count"] == len(scored.unknowns)
