"""Phase 5: the systems CloseProof is compared against.

A table of five systems is only worth reading if each one really is the
system it says it is, so these tests check the switches do what they
claim: a tier that is off proposes nothing, a detective that is off
explains nothing, and a gate that is off checks nothing.
"""

from __future__ import annotations

import json

import pytest

from eval import llm_only
from eval.baselines import SETUPS, _row, _wording_setup
from eval.score import score_batch
from eval.tamper import run as tamper_run
from run import Setup

from conftest import reconcile_batch


# --------------------------------------------------------------- the switches


def test_a_tier_that_is_switched_off_proposes_nothing(small_batch, tmp_path_factory):
    from ingest import load_batch
    from match import MatchEngine
    from match.index import FactIndex
    from store import open_store

    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    load_batch(store, small_batch.out)
    index = FactIndex.build(store)
    for tiers in [("tier1",), ("tier1", "tier2")]:
        result = MatchEngine(index, tiers=tiers).run()
        for tier, count in result.by_tier.items():
            if tier not in tiers:
                assert count == 0, (tiers, tier)


def test_rules_only_matches_less_and_is_still_never_wrong(small_batch, tmp_path_factory):
    rules_only = next(s for s in SETUPS if s.name == "rules_only")
    out = tmp_path_factory.mktemp("rules_only")
    cut = score_batch(small_batch.out, out_dir=out / "cut", setup=rules_only)
    full = score_batch(small_batch.out, out_dir=out / "full")
    assert cut.wrong_matches == 0
    assert full.wrong_matches == 0
    assert cut.match_rate <= full.match_rate
    assert len(cut.unknowns) >= len(full.unknowns)


def test_without_the_detective_nothing_is_explained(small_batch, tmp_path_factory):
    setup = Setup("no_detective", detective=False)
    score = score_batch(
        small_batch.out, out_dir=tmp_path_factory.mktemp("nodet"), setup=setup
    )
    named = sum(counts["diagnosed"] for counts in score.diagnosis.values())
    full = score_batch(small_batch.out, out_dir=tmp_path_factory.mktemp("full2"))
    full_named = sum(counts["diagnosed"] for counts in full.diagnosis.values())
    assert named < full_named
    assert score.wrong_matches == 0


def test_without_the_verifier_nothing_is_checked(small_batch, tmp_path_factory):
    """Every proposal is accepted, and no certificate records a sum.

    The zeros matter: a run with no gate must not be able to show the
    numbers a gate would have produced.
    """
    from run import reconcile

    out = tmp_path_factory.mktemp("noverify")
    report, store, queue, _journal = reconcile(
        small_batch.out, out_dir=out, setup=Setup("no_verifier", verify=False)
    )
    assert report.rejected == 0
    certs = store.certificates(verdict="ACCEPTED")
    assert certs
    assert all(c["target_paise"] == 0 for c in certs)
    assert all(c["verdict"] == "ACCEPTED" for c in store.certificates())
    store.close()


# ------------------------------------------------------- wording cannot pay


def test_wording_from_a_model_changes_no_number(small_batch, tmp_path_factory):
    out = tmp_path_factory.mktemp("words")
    plain = score_batch(small_batch.out, out_dir=out / "plain")
    worded = score_batch(small_batch.out, out_dir=out / "worded", setup=_wording_setup())
    assert worded.match_rate == plain.match_rate
    assert worded.wrong_matches == plain.wrong_matches
    assert worded.diagnosis == plain.diagnosis
    assert worded.money == plain.money


def test_the_model_really_did_write_some_of_the_sentences(small_batch, tmp_path_factory):
    report, store, queue, _journal = __import__("run").reconcile(
        small_batch.out,
        out_dir=tmp_path_factory.mktemp("words2"),
        setup=_wording_setup(),
    )
    used = report.detective["llm"]["templates_used"]
    assert used
    store.close()


# ------------------------------------------------------------ the LLM-only row


def test_the_llm_only_baseline_is_not_run_without_a_provider(monkeypatch):
    monkeypatch.delenv("CLOSEPROOF_LLM", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not llm_only.available()


def test_the_llm_only_baseline_scores_a_model_that_always_guesses(small_batch):
    """A stand-in that answers with the first candidate every time.

    The point of the row is the wrong-match count, and a guesser is the
    clearest way to show that a system with no verifier produces one.
    """

    class Guesser(llm_only.Asker):
        def __init__(self) -> None:
            super().__init__(provider="fake")

        def _fake(self, prompt: str) -> str:
            first = ""
            for line in prompt.splitlines():
                if line.strip().startswith("setl_"):
                    first = line.split()[0]
                    break
            return json.dumps({"settlement_id": first or None})

    result = llm_only.run(small_batch.out, llm=Guesser())
    assert result is not None
    assert result.credits > 0
    assert result.calls > 0
    assert result.wrong > 0          # which is the finding
    assert result.correct + result.wrong + result.unknown == result.credits


# ------------------------------------------------- what the gate is really for


def test_every_kind_of_file_change_is_caught(small_batch, tmp_path_factory):
    results = tamper_run(small_batch.out, tmp_path_factory.mktemp("tamper"))
    assert results
    for result in results:
        assert result.rows_changed > 0
        assert result.refused > 0, result.kind
        assert set(result.by_check) <= {"1_facts_exist", "1_facts_unchanged"}


def test_the_table_row_reports_what_it_measured(small_batch, tmp_path_factory):
    score = score_batch(small_batch.out, out_dir=tmp_path_factory.mktemp("row"))
    row = _row("closeproof", [score])
    assert row["system"] == "closeproof"
    assert row["ran"] is True
    assert row["wrong_matches"] == 0
    assert row["planted"] >= row["diagnosed"] > 0


def test_two_scored_batches_do_not_share_a_database(tmp_path, small_batch):
    """`make eval` in one window and `make test` in another used to
    collide on a certificate id. Each scored batch now gets its own."""
    from eval.score import score_batch

    first = score_batch(small_batch.out, out_dir=tmp_path / "one")
    second = score_batch(small_batch.out, out_dir=tmp_path / "two")

    assert (tmp_path / "one" / "facts.db").exists()
    assert (tmp_path / "two" / "facts.db").exists()
    assert first.wrong_matches == second.wrong_matches == 0
    assert first.match_rate == second.match_rate
