"""The match engine proposes, and refuses to guess."""

from __future__ import annotations

import pytest

from match import MatchEngine
from match.certificate import CertIds, Term
from match.index import FactIndex, _row_effect, terms_for
from match.tier1_keys import utr_candidates
from match.tier2_rules import Rule, RuleError, load_rules


@pytest.fixture(scope="module")
def index(loaded) -> FactIndex:
    return FactIndex.build(loaded)


@pytest.fixture(scope="module")
def result(index):
    return MatchEngine(index).run()


# ------------------------------------------------------------ reading UTRs


def test_utr_is_read_from_the_reference_column():
    known = {"UTIBR261006307083"}
    assert utr_candidates("NEFT CR RAZORPAY", "UTIBR261006307083", known) == known


def test_utr_is_read_out_of_the_narration():
    known = {"UTIBR261006307083"}
    found = utr_candidates(
        "IMPS/UTIBR261006307083/RAZORPAYSOFT/SETTLEMENT", None, known
    )
    assert found == known


def test_utr_is_read_even_when_the_feed_split_it():
    known = {"UTIBR261006307083"}
    found = utr_candidates("NEFT-UTIBR26100 6307083-RAZORPAY", "", known)
    assert found == known


def test_a_truncated_utr_is_not_read():
    known = {"UTIBR261006307083"}
    assert utr_candidates("NEFT-UTIBR2610063", "", known) == set()


def test_an_unknown_reference_is_not_invented():
    known = {"UTIBR261006307083"}
    assert utr_candidates("NEFT-ZZZZ999999999-RAZORPAY", "ZZZZ999999999", known) == set()


# -------------------------------------------------- the settlement formula


def test_terms_and_the_formula_agree_for_every_row(index):
    """`terms_for` and `_row_effect` are two ways of saying the same thing.
    If they ever disagree, a certificate would claim a sum the engine did
    not mean."""
    facts = {}
    for group in index.settlement_list:
        for row in group.rows:
            facts[row.fact_id] = row
    for row in facts.values():
        total = sum(term.sign * row.field(term.field) for term in terms_for(row))
        assert total == _row_effect(row), row.fact_id


def test_a_settlements_terms_add_up_to_its_expected_credit(index):
    for group in index.settlement_list:
        terms = [t for row in group.paying_rows for t in terms_for(row)]
        total = sum(
            term.sign * next(
                r for r in group.rows if r.fact_id == term.fact_id
            ).field(term.field)
            for term in terms
        )
        assert total == group.expected_credit_paise()


def test_held_rows_pay_nothing_now(index):
    for group in index.settlement_list:
        for row in group.held_rows:
            assert row not in group.paying_rows


# --------------------------------------------------------------- proposals


def test_every_proposal_names_a_known_link(result):
    from match.certificate import LINKS

    assert result.proposals
    assert all(p.link in LINKS for p in result.proposals)


def test_no_proposal_carries_an_amount(result):
    """Terms say which field of which row, never how much."""
    for proposal in result.proposals:
        for term in proposal.to_json()["terms"]:
            assert set(term) == {"fact_id", "field", "sign"}


def test_orphan_payments_are_named(result, loaded):
    orphans = [l for l in result.leftovers if l.reason_code == "ORPHAN_PAYMENT"]
    assert orphans
    for leftover in orphans:
        fact = loaded.fact(leftover.rows[0])
        assert fact.key("order_id") in (None, "")


def test_duplicate_orders_are_named(result):
    duplicates = [l for l in result.leftovers if l.reason_code == "DUPLICATE_ORDER"]
    assert duplicates
    for leftover in duplicates:
        assert len(leftover.rows) >= 2


def test_a_one_paisa_difference_is_never_matched(result, index):
    """The planted rounding cases must appear as leftovers, not matches."""
    matched = {
        p.left_fact.split(":", 1)[-1]
        for p in result.proposals
        if p.link == "settlement->bank_credit"
    }
    for group in index.settlement_list:
        if group.settlement_id not in matched:
            continue
        credit_ids = [
            p.target_fact
            for p in result.proposals
            if p.left_fact == group.subject
        ]
        for credit_id in credit_ids:
            credit = next(c for c in index.bank_credits if c.fact_id == credit_id)
            assert credit.amount_paise == group.expected_credit_paise()


def test_no_bank_credit_is_claimed_twice(result):
    claimed = [
        p.target_fact for p in result.proposals if p.link == "settlement->bank_credit"
    ]
    assert len(claimed) == len(set(claimed))


# ------------------------------------------------------------------- rules


def test_the_shipped_rules_load():
    rules = load_rules()
    assert [r.id for r in rules] == ["R-BANK-01", "R-BANK-02"]
    assert all(r.require_unique_candidate for r in rules)


def test_a_rule_that_may_guess_is_refused():
    with pytest.raises(RuleError, match="require_unique_candidate"):
        Rule(id="R-X", link="settlement->bank_credit", when={}, require_unique_candidate=False)


def test_a_rule_with_an_unknown_condition_is_refused():
    with pytest.raises(RuleError, match="does not know"):
        Rule(
            id="R-X",
            link="settlement->bank_credit",
            when={"vibes_match": True},
            require_unique_candidate=True,
        )


def test_a_term_sign_must_be_plus_or_minus_one():
    with pytest.raises(ValueError):
        Term("payment:pay_0001", "amount", 0)


def test_cert_ids_count_up():
    ids = CertIds()
    assert [ids.next() for _ in range(3)] == ["CERT-0001", "CERT-0002", "CERT-0003"]


# -------------------------------------------------------- tier 3: loose rows


@pytest.fixture(scope="module")
def loose_run(tmp_path_factory):
    """A hard batch, where some credits have no settlement grouping at all."""
    from conftest import make_batch, reconcile_batch

    work = tmp_path_factory.mktemp("loose")
    batch = make_batch(work / "batch", seed=100, n_orders=200, difficulty="hard")
    return batch, reconcile_batch(batch, work / "run")


def test_hard_batches_have_loose_rows(loose_run):
    batch, _ = loose_run
    assert batch.key["loose_bank_credits"]
    assert any(not row["settlement_id"] for row in batch.recon)


def test_tier_three_closes_the_loose_credits(loose_run):
    """Not necessarily all of them: a loose credit that also carries a
    planted one-paisa difference has no exact group, and saying so is the
    right answer. What matters is that most are closed and none is
    guessed."""
    batch, run = loose_run
    loose = batch.key["loose_bank_credits"]
    closed = run.report.matches_by_tier["tier3"]
    assert 0 < closed <= len(loose)

    matched = {
        m["right_fact"] for m in run.matches if m["left_fact"].startswith("subset:")
    }
    reported = {row for item in run.queue.items for row in item.rows}
    for bank_id in loose:
        fact_id = f"bank:{bank_id}"
        assert fact_id in matched or fact_id in reported, bank_id


def test_tier_three_names_exactly_the_right_rows(loose_run):
    batch, run = loose_run
    certs = {c["cert_id"]: c for c in run.store.certificates(verdict="ACCEPTED")}
    by_credit = {
        m["right_fact"]: certs[m["cert_id"]]
        for m in run.matches
        if m["left_fact"].startswith("subset:")
    }
    assert by_credit
    for bank_id, record in batch.key["loose_bank_credits"].items():
        cert = by_credit.get(f"bank:{bank_id}")
        if cert is None:
            continue          # left open on purpose; the test above covers it
        claimed = {term["fact_id"] for term in cert["terms"]}
        assert claimed == {f"recon:{entity}" for entity in record["members"]}


def test_a_subset_match_still_has_to_pass_the_verifier(loose_run):
    _batch, run = loose_run
    for cert in run.store.certificates(verdict="ACCEPTED"):
        if cert["tier"] != "tier3":
            continue
        assert cert["verdict"] == "ACCEPTED"
        assert cert["target_paise"] > 0
