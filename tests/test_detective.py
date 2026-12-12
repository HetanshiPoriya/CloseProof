"""Phase 4: the gap detective.

The detective is the only part of CloseProof that reasons about *why*,
and it is the part a reader will trust least, so these tests are about
the limits rather than the happy path: it must not name a reason it
cannot prove, it must refuse an ambiguous gap, and it must not let a
model put a number anywhere.
"""

from __future__ import annotations

import copy
import json

import pytest

from detective.case import Candidate, Case
from detective.leaks import FINDING_CODES, LEAK_CODES
from detective.llm import LLM, FakeLLM
from detective.solver import explain
from detective.wording import TEMPLATES, say, template_error
from verifier.reasons import CHECKS

from conftest import make_batch, reconcile_batch


# ------------------------------------------------------------- the solver


def case_for(credit: int, expected: int) -> Case:
    return Case(
        case_id="CASE-1",
        settlement_id="setl_0001",
        credit_fact="bank:BNK-0001",
        credit_paise=credit,
        expected_paise=expected,
        baseline_terms=[("order:order_0001", "amount", 1)],
    )


def candidate(code: str, delta: int, row: str = "recon:rfnd_0001") -> Candidate:
    return Candidate(
        code=code,
        rows=[row],
        paise=abs(delta),
        delta_paise=delta,
        terms=[(row, "amount", -1 if delta < 0 else 1)],
        evidence="made up for the test",
    )


def test_the_one_set_that_fits_exactly_is_chosen():
    found = explain(
        case_for(credit=9_000, expected=10_000),
        [
            candidate("FEE_ON_REFUND", -1_000),
            candidate("ADJUSTMENT", -400, "recon:adj_0001"),
            candidate("PARTIAL_REFUND", -350, "recon:rfnd_0002"),
        ],
    )
    assert found.status == "EXPLAINED"
    assert [c.code for c in found.chosen] == ["FEE_ON_REFUND"]
    assert found.residual_paise == 0


def test_a_small_set_does_not_beat_a_larger_one_that_also_fits():
    """The design document asks for the smallest set. Uniqueness has to
    win over it: one refund and two other rows can add up to the same
    gap, and picking the shorter story would be a guess."""
    found = explain(
        case_for(credit=9_000, expected=10_000),
        [
            candidate("FEE_ON_REFUND", -1_000),
            candidate("ADJUSTMENT", -400, "recon:adj_0001"),
            candidate("PARTIAL_REFUND", -600, "recon:rfnd_0002"),
        ],
    )
    assert found.status == "AMBIGUOUS"


def test_two_sets_that_both_fit_make_the_case_ambiguous():
    """The same arithmetic, two stories. CloseProof tells both."""
    found = explain(
        case_for(credit=9_000, expected=10_000),
        [
            candidate("FEE_ON_REFUND", -1_000),
            candidate("ADJUSTMENT", -1_000, "recon:adj_0001"),
        ],
    )
    assert found.status == "AMBIGUOUS"
    assert found.others


def test_a_gap_nothing_adds_up_to_is_left_unexplained():
    found = explain(
        case_for(credit=9_000, expected=10_000),
        [candidate("ADJUSTMENT", -400, "recon:adj_0001")],
    )
    assert found.status == "UNEXPLAINED"
    assert "add up" in found.why


def test_one_paisa_with_no_row_behind_it_is_rounding():
    found = explain(case_for(credit=9_999, expected=10_000), [])
    assert found.status == "EXPLAINED"
    assert [c.code for c in found.chosen] == ["ROUNDING"]
    assert found.residual_paise == -1


def test_a_rounding_claim_stops_at_one_paisa():
    found = explain(case_for(credit=9_990, expected=10_000), [])
    assert found.status == "UNEXPLAINED"


def test_rounding_rides_along_with_a_real_reason():
    found = explain(
        case_for(credit=8_999, expected=10_000),
        [candidate("FEE_ON_REFUND", -1_000)],
    )
    assert found.status == "EXPLAINED"
    assert sorted(c.code for c in found.chosen) == ["FEE_ON_REFUND", "ROUNDING"]
    assert found.residual_paise == -1


def test_a_balanced_batch_needs_no_reason_at_all():
    found = explain(case_for(credit=10_000, expected=10_000), [])
    assert found.status == "EXPLAINED"
    assert found.chosen == []


# --------------------------------------------- what the verifier will take


def test_every_code_the_detective_can_name_has_a_check():
    """An unverifiable reason is refused by check 5, so a code without a
    check could never reach a user. This test is how we notice."""
    for code in LEAK_CODES + FINDING_CODES:
        assert code in CHECKS, code


def test_every_template_passes_its_own_validator():
    for code, text in TEMPLATES.items():
        assert template_error(code, text) is None, (code, text)


# ----------------------------------------------------------------- the LLM


def test_with_no_provider_nothing_is_called():
    llm = LLM()
    assert not llm.enabled
    assert llm.templates(["FEE_ON_REFUND"]) == {}
    assert llm.uses == []


def test_a_template_with_a_digit_in_it_is_thrown_away():
    llm = FakeLLM({"ADJUSTMENT": "A fee of 500 rupees was taken ({rows})."})
    assert llm.templates(["ADJUSTMENT"]) == {}
    assert "digit" in llm.uses[0].rejected["ADJUSTMENT"]


def test_a_template_that_drops_the_amount_is_thrown_away():
    llm = FakeLLM({"ADJUSTMENT": "Something happened on {rows}."})
    assert llm.templates(["ADJUSTMENT"]) == {}


def test_a_template_with_an_unknown_placeholder_is_thrown_away():
    llm = FakeLLM({"ADJUSTMENT": "{amount} went missing from {ledger}."})
    assert llm.templates(["ADJUSTMENT"]) == {}


def test_a_good_template_is_used_and_the_numbers_still_come_from_code():
    llm = FakeLLM(
        {"ADJUSTMENT": "Razorpay moved {amount} on {rows} without a payment."}
    )
    templates = llm.templates(["ADJUSTMENT"])
    assert templates
    sentence = say(
        candidate("ADJUSTMENT", -1_000, "recon:adj_0001"),
        case_for(9_000, 10_000),
        templates,
    )
    assert "INR 10.00" in sentence      # the model never writes the number
    assert "recon:adj_0001" in sentence


def test_an_answer_that_is_not_json_costs_nothing():
    llm = FakeLLM("I would rather write a poem.")
    assert llm.templates(["ADJUSTMENT"]) == {}
    assert llm.uses[0].error


def test_the_second_ask_comes_from_the_cache(tmp_path):
    llm = FakeLLM(
        {"ADJUSTMENT": "Razorpay moved {amount} on {rows}."},
        cache_path=tmp_path / "llm.json",
    )
    llm.templates(["ADJUSTMENT"])
    again = FakeLLM("this answer is never asked for", cache_path=tmp_path / "llm.json")
    assert again.templates(["ADJUSTMENT"])
    assert again.uses[0].cached


# ------------------------------------------------------------- end to end


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    """A batch with nothing planted: the detective must stay quiet."""
    batch = make_batch(
        tmp_path_factory.mktemp("clean"),
        seed=7,
        n_orders=80,
        days=20,
        chaos_rate=0.0,
        ensure_all_codes=False,
        n_traps=0,
        bank_noise=False,
        loose_rate=0.0,
    )
    return reconcile_batch(batch, tmp_path_factory.mktemp("clean_run"))


def test_a_clean_batch_gets_no_invented_reasons(clean):
    """Nothing is planted, so the detective has nothing to find.

    One thing is still real: percentage fees round, so a batch can be a
    paisa away from its own rows with no chaos at all. That is a true
    ROUNDING diagnosis, not an invented one, and it is the only code
    allowed to appear here.
    """
    stats = clean.report.detective
    assert stats["cases"] > 0
    assert set(stats["by_reason"]) <= {"ROUNDING"}
    assert stats["unexplained"] == 0
    assert stats["ambiguous"] == 0
    assert clean.queue.unknowns == []


def test_a_planted_batch_is_diagnosed_and_every_reason_is_certified(run):
    stats = run.report.detective
    assert stats["cases"] > 0
    assert stats["diagnoses"] > 0
    assert stats["diagnoses_refused"] == 0
    assert stats["unexplained"] == 0
    assert stats["ambiguous"] == 0


def test_a_diagnosis_names_rows_and_an_action_a_person_can_take(run):
    diagnosed = [i for i in run.queue.items if i.status == "DIAGNOSED"]
    assert diagnosed
    for item in diagnosed:
        assert item.rows
        assert item.explanation.strip()
        assert item.suggested_action.strip()
        assert not any(ch.isdigit() for ch in item.reason_code)


def test_the_detective_proves_its_explanations_like_any_other_match(run):
    certs = run.accepted("ledger->bank_credit")
    assert certs
    for cert in certs:
        assert cert["reasons"]
        # a certificate's terms never carry an amount
        for term in cert["terms"]:
            assert set(term) == {"fact_id", "field", "sign"}


def test_the_same_batch_is_diagnosed_the_same_way_twice(small_batch, tmp_path_factory):
    first = reconcile_batch(small_batch, tmp_path_factory.mktemp("twice1"))
    second = reconcile_batch(small_batch, tmp_path_factory.mktemp("twice2"))
    assert first.report.detective["by_reason"] == second.report.detective["by_reason"]
    assert [i.to_record() for i in first.queue.items] == [
        i.to_record() for i in second.queue.items
    ]
