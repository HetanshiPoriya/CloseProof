"""Phase 6: the rule learner.

A system that writes its own rules is the easiest place in this project
to fool yourself, so these tests are about the guard rails: the learner
may not read the reporting seeds, may not promote a rule the verifier
refused, may not promote one that has not been in shadow mode long
enough, and may not label a credit a settlement could account for.
"""

from __future__ import annotations

import json

import pytest

from learn.backtest import Backtest, backtest_match_rule, backtest_outside_pattern
from learn.classify import CODE, OutsidePattern, label, outside_patterns
from learn.ledger import SHADOW_BATCHES, Ledger
from learn.observe import longest_prefix_shown, observe
from learn.propose import Candidate, propose
from learn.rules import learned_rules, write_learned

from conftest import make_batch


@pytest.fixture(scope="module")
def seen(tmp_path_factory):
    """Two small batches, observed the way the learner observes them."""
    root = tmp_path_factory.mktemp("learn")
    batches = [
        make_batch(root / f"b{seed}", seed=seed, n_orders=60, days=20)
        for seed in (1, 2)
    ]
    return observe([b.out for b in batches], out_root=root / "out")


# -------------------------------------------------------------- observing


def test_a_utr_is_measured_as_the_text_actually_shows_it():
    assert longest_prefix_shown("NEFT-ABC123456789-RAZORPAY", "", "ABC123456789") == 12
    assert longest_prefix_shown("NEFT-ABC1234-RAZORPAY", "", "ABC123456789") == 7
    assert longest_prefix_shown("NEFT-ACH CREDIT", "ABC123456789", "ABC123456789") == 12
    assert longest_prefix_shown("NOTHING HERE", "", "ABC123456789") == 0


def test_observation_splits_credits_by_what_the_verifier_certified(seen):
    assert seen.credits
    assert seen.matched
    assert seen.unmatched
    assert all(c.matched_settlement for c in seen.matched)
    assert not any(c.matched_settlement for c in seen.unmatched)


def test_the_learner_reads_no_answer_key():
    """The evidence a rule is built from comes from the files and the
    verifier, never from the truth. This is a source check, because it is
    the one mistake that would quietly invalidate every number."""
    from pathlib import Path

    for name in ("observe.py", "propose.py", "backtest.py", "ledger.py", "classify.py"):
        text = Path("learn", name).read_text(encoding="utf-8")
        assert "answer_key" not in text, name
        assert "Truth" not in text, name


# --------------------------------------------------------------- proposing


def test_a_word_seen_only_on_unexplained_credits_becomes_a_candidate(seen):
    candidates = propose(seen)
    patterns = [c for c in candidates if c.kind == "outside_pattern"]
    assert patterns
    for candidate in patterns:
        assert candidate.evidence["seen_on_matched_credits"] == 0
        assert candidate.evidence["seen_on_unmatched_credits"] >= 3


def test_candidates_are_the_same_every_time(seen):
    assert [c.rule_id for c in propose(seen)] == [c.rule_id for c in propose(seen)]


# --------------------------------------------------------------- the ledger


def test_a_rule_needs_three_clean_runs_before_it_may_publish(tmp_path):
    ledger = Ledger.load(tmp_path / "ledger.json")
    candidate = Candidate(
        rule_id="L-OUT-TEST",
        kind="outside_pattern",
        body={"pattern": r"\bTEST\b", "word": "TEST", "link": "settlement->bank_credit"},
    )
    entry = ledger.see(candidate)
    for run in range(SHADOW_BATCHES - 1):
        ledger.record("L-OUT-TEST", {"clean": True, "closed": 1, "batch": f"b{run}"})
        assert not entry.ready
    ledger.record("L-OUT-TEST", {"clean": True, "closed": 1, "batch": "last"})
    assert entry.ready
    ledger.promote("L-OUT-TEST")
    assert entry.enabled
    assert ledger.enabled == [entry]


def test_one_bad_run_retires_a_rule_that_was_already_enabled(tmp_path):
    ledger = Ledger.load(tmp_path / "ledger.json")
    candidate = Candidate(
        rule_id="L-OUT-TEST", kind="outside_pattern", body={"pattern": "X", "word": "X"}
    )
    ledger.see(candidate)
    for _ in range(SHADOW_BATCHES):
        ledger.record("L-OUT-TEST", {"clean": True, "closed": 1})
    ledger.promote("L-OUT-TEST")
    ledger.record("L-OUT-TEST", {"clean": False, "closed": 0, "why": "it went wrong"})
    entry = ledger.entries["L-OUT-TEST"]
    assert entry.retired
    assert not entry.enabled
    assert "went wrong" in entry.retired_because


def test_a_rule_that_closes_nothing_is_never_promoted(tmp_path):
    ledger = Ledger.load(tmp_path / "ledger.json")
    ledger.see(
        Candidate(rule_id="L-IDLE", kind="outside_pattern", body={"pattern": "X"})
    )
    for _ in range(SHADOW_BATCHES + 2):
        ledger.record("L-IDLE", {"clean": True, "closed": 0})
    entry = ledger.entries["L-IDLE"]
    assert not entry.ready
    assert entry.idle


def test_the_ledger_survives_a_round_trip(tmp_path):
    ledger = Ledger.load(tmp_path / "ledger.json")
    ledger.see(
        Candidate(
            rule_id="L-OUT-TEST",
            kind="outside_pattern",
            body={"pattern": r"\bTEST\b", "word": "TEST"},
            evidence={"seen_on_unmatched_credits": 4, "batches": ["b1"]},
        )
    )
    ledger.record("L-OUT-TEST", {"clean": True, "closed": 2})
    ledger.save()
    again = Ledger.load(tmp_path / "ledger.json")
    assert again.entries["L-OUT-TEST"].evidence["seen_on_unmatched_credits"] == 4
    assert again.entries["L-OUT-TEST"].clean_runs == 1


# -------------------------------------------------------------- the guards


def test_the_learner_refuses_the_reporting_seeds():
    from learn.__main__ import LearnError, learn

    with pytest.raises(LearnError) as raised:
        learn(seeds=(1, 102))
    assert "102" in str(raised.value)


def test_a_pattern_that_ever_hit_a_matched_credit_fails_its_backtest(seen):
    """The strongest word on a matched credit is RAZORPAY, so a pattern
    built from it must fail - which is the test."""
    candidate = Candidate(
        rule_id="L-OUT-RAZORPAY",
        kind="outside_pattern",
        body={"pattern": r"\bRAZORPAY\b", "word": "RAZORPAY"},
    )
    runs = backtest_outside_pattern(candidate, seen)
    assert runs
    assert any(not run.clean for run in runs)
    assert any("did go with a settlement" in run.why for run in runs if run.why)


def test_a_learned_rule_the_verifier_refuses_is_not_clean(tmp_path, small_batch):
    """A rule that matches on a partial reference and nothing else will
    propose certificates whose sums do not add up. The verifier refuses
    them, and the backtest has to notice."""
    candidate = Candidate(
        rule_id="L-BANK-RECKLESS",
        kind="match_rule",
        body={
            "id": "L-BANK-RECKLESS",
            "link": "settlement->bank_credit",
            "when": {"utr_prefix_min_length": 4},
            "require_unique_candidate": True,
            "description": "a prefix, and nothing else: deliberately reckless",
        },
    )
    result = backtest_match_rule(candidate, small_batch.out, out_root=tmp_path)
    assert isinstance(result, Backtest)
    if not result.clean:
        assert result.refused or result.ambiguous or result.why
    else:
        # if it happened to close nothing badly, it must at least not have
        # certified a single thing the verifier would not take
        assert result.refused == 0


# ------------------------------------------------------- using what we know


def test_a_learned_label_is_only_used_where_nothing_else_explains_the_credit(run):
    """End to end: with the shipped ledger, any OUTSIDE_RAZORPAY exception
    must name a credit that no settlement matched."""
    matched = {
        m["right_fact"]
        for m in run.store.matches()
        if m["link"] == "settlement->bank_credit"
    }
    for item in run.queue.items:
        if item.reason_code != CODE:
            continue
        assert not (set(item.rows) & matched)
        assert item.status == "DIAGNOSED"


def test_a_label_on_a_credit_a_settlement_explains_is_refused(run):
    """The gate checks the half of the claim that is checkable."""
    from verifier import Verifier

    verifier = Verifier(run.store, run.batch.out)
    matched = [
        m["right_fact"]
        for m in run.store.matches()
        if m["link"] == "settlement->bank_credit"
    ]
    assert matched
    problem = verifier.check_reason(
        {"code": CODE, "rows": [matched[0]], "paise": 1}
    )
    assert problem


def test_the_shipped_ledger_and_rules_file_agree():
    ledger = Ledger.load()
    promoted = {e.rule_id for e in ledger.enabled if e.kind == "match_rule"}
    assert {r.id for r in learned_rules()} == promoted


def test_patterns_are_read_from_the_ledger_only_once_promoted(tmp_path):
    ledger = Ledger.load(tmp_path / "ledger.json")
    ledger.see(
        Candidate(
            rule_id="L-OUT-TEST",
            kind="outside_pattern",
            body={"pattern": r"\bTEST\b", "word": "TEST"},
            evidence={"seen_on_unmatched_credits": 3, "batches": ["b"]},
        )
    )
    ledger.save()
    assert outside_patterns(tmp_path / "ledger.json") == []
    ledger.promote("L-OUT-TEST")
    ledger.save()
    found = outside_patterns(tmp_path / "ledger.json")
    assert [p.rule_id for p in found] == ["L-OUT-TEST"]
    assert label("NEFT CR-TEST-SOMEONE", found) is not None
    assert label("NEFT CR-RAZORPAY SOFTWARE", found) is None


def test_writing_the_learned_rules_file_keeps_it_loadable(tmp_path):
    path = tmp_path / "learned.yaml"
    write_learned(
        [
            {
                "id": "L-BANK-TEST",
                "link": "settlement->bank_credit",
                "when": {"amount_equal": True, "utr_prefix_min_length": 10},
                "require_unique_candidate": True,
                "description": "a test rule",
            }
        ],
        path,
    )
    rules = learned_rules(path)
    assert [r.id for r in rules] == ["L-BANK-TEST"]
    assert rules[0].when["utr_prefix_min_length"] == 10
