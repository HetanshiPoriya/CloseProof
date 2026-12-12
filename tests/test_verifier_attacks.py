"""Attacking the verifier.

Hypothesis builds thousands of tampered certificates out of real ones:
it flips signs, swaps fields, drops terms, points them at other rows and
moves the target. The property under test is not "every tamper is
rejected" - some tampers change nothing, because the field they touched
holds zero paise. It is stricter and more useful than that:

    a certificate is accepted if and only if its terms really add up to
    its target, and nothing else about the certificate can change that.

So the verifier may never accept a wrong sum, and may never reject a
right one for the wrong reason.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ingest import load_batch
from match import MatchEngine
from match.index import FactIndex
from store import open_store
from verifier import Verifier
from verifier.verify import ALLOWED_FIELDS

ATTACK_SETTINGS = settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@pytest.fixture(scope="module")
def target(small_batch, tmp_path_factory):
    work = tmp_path_factory.mktemp("attack")
    batch = work / "batch"
    batch.mkdir()
    for path in Path(small_batch.out).glob("*"):
        if path.is_file():
            (batch / path.name).write_bytes(path.read_bytes())
    store = open_store(f"sqlite+pysqlite:///{(work / 'facts.db').as_posix()}", fresh=True)
    load_batch(store, batch)
    proposals = MatchEngine(FactIndex.build(store)).run().proposals
    verifier = Verifier(store, batch)
    facts = {f.fact_id: f for f in store.facts()}
    certs = [p.to_json() for p in proposals]
    return verifier, facts, certs


def true_sum(facts, cert) -> int | None:
    """What the terms really add up to, or None if they cannot be added."""
    total = 0
    for term in cert["terms"]:
        fact = facts.get(term["fact_id"])
        if fact is None:
            return None
        if term["field"] not in ALLOWED_FIELDS or term["sign"] not in (1, -1):
            return None
        value = fact.field(term["field"])
        if value is None:
            return None
        total += term["sign"] * value
    return total


def target_paise(facts, cert) -> int | None:
    fact = facts.get(cert["target"]["fact_id"])
    return None if fact is None else fact.field("amount")


@st.composite
def tampered(draw, certs, fact_ids):
    cert = copy.deepcopy(draw(st.sampled_from(certs)))
    attack = draw(
        st.sampled_from(
            [
                "flip_sign",
                "swap_field",
                "drop_term",
                "duplicate_term",
                "repoint_term",
                "move_target",
                "break_sign",
                "nonsense_field",
                "nothing",
            ]
        )
    )
    if not cert["terms"]:
        return cert, attack
    index = draw(st.integers(min_value=0, max_value=len(cert["terms"]) - 1))

    if attack == "flip_sign":
        cert["terms"][index]["sign"] = -cert["terms"][index]["sign"]
    elif attack == "swap_field":
        cert["terms"][index]["field"] = draw(st.sampled_from(sorted(ALLOWED_FIELDS)))
    elif attack == "drop_term":
        cert["terms"].pop(index)
    elif attack == "duplicate_term":
        cert["terms"].append(dict(cert["terms"][index]))
    elif attack == "repoint_term":
        cert["terms"][index]["fact_id"] = draw(st.sampled_from(fact_ids))
    elif attack == "move_target":
        cert["target"]["fact_id"] = draw(st.sampled_from(fact_ids))
    elif attack == "break_sign":
        cert["terms"][index]["sign"] = draw(
            st.integers(min_value=-5, max_value=5).filter(lambda s: s not in (1, -1))
        )
    elif attack == "nonsense_field":
        cert["terms"][index]["field"] = draw(
            st.text(min_size=1, max_size=8).filter(lambda s: s not in ALLOWED_FIELDS)
        )
    return cert, attack


@ATTACK_SETTINGS
@given(data=st.data())
def test_a_tampered_certificate_is_accepted_only_if_it_is_still_true(data, target):
    verifier, facts, certs = target
    fact_ids = sorted(facts)
    cert, attack = data.draw(tampered(certs, fact_ids))

    verifier.reset()
    verdict = verifier.verify(cert)

    wanted = target_paise(facts, cert)
    actual = true_sum(facts, cert)

    if not cert["terms"]:
        assert not verdict.accepted
        return
    if wanted is None or actual is None or wanted != actual:
        assert not verdict.accepted, (attack, cert)
        assert verdict.failed_check in (
            "1_facts_exist",
            "1_facts_unchanged",
            "2_sum_is_exact",
            "4_dates_make_sense",
        )
    else:
        # The sum is still exact. The only honest reason left to refuse is
        # a date outside the window.
        assert verdict.accepted or verdict.failed_check == "4_dates_make_sense", (
            attack,
            verdict.failed_check,
            verdict.detail,
        )


@ATTACK_SETTINGS
@given(data=st.data())
def test_the_verifier_never_accepts_a_sum_it_did_not_check(data, target):
    """Whatever is thrown at it, an accepted verdict always reports a sum
    that equals the target."""
    verifier, facts, certs = target
    cert, _ = data.draw(tampered(certs, sorted(facts)))
    verifier.reset()
    verdict = verifier.verify(cert)
    if verdict.accepted:
        assert verdict.sum_paise == verdict.target_paise
        assert verdict.sum_paise == true_sum(facts, cert)


@ATTACK_SETTINGS
@given(
    code=st.text(min_size=1, max_size=12),
    rows=st.lists(st.text(max_size=8), max_size=3),
)
def test_an_unknown_reason_is_never_taken_on_trust(code, rows, target):
    verifier, facts, certs = target
    from verifier.reasons import CHECKS

    if code in CHECKS:
        return
    cert = copy.deepcopy(certs[0])
    cert["reasons"] = [{"code": code, "rows": rows}]
    verifier.reset()
    verdict = verifier.verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "5_reasons_are_true"


@ATTACK_SETTINGS
@given(index=st.integers(min_value=0, max_value=50))
def test_no_certificate_can_be_used_twice(index, target):
    verifier, facts, certs = target
    cert = certs[index % len(certs)]
    verifier.reset()
    first = verifier.verify(cert)
    second = verifier.verify(copy.deepcopy(cert))
    assert first.accepted
    assert not second.accepted
    assert second.failed_check == "3_no_double_use"


# ------------------------------------------------- attacking the residual

# A residual is the one thing a certificate may claim that no term backs,
# so it is the one new way to smuggle money past check 2. These are the
# tests that close it.


@pytest.mark.parametrize("residual", [1, -1])
def test_a_residual_without_a_rounding_reason_is_refused(residual, target):
    verifier, facts, certs = target
    cert = copy.deepcopy(certs[0])
    cert["residual_paise"] = residual
    cert["reasons"] = []
    verdict = verifier.verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "2_sum_is_exact"


@pytest.mark.parametrize("residual", [2, -2, 100, -5000])
def test_a_residual_larger_than_a_paisa_is_refused(residual, target):
    verifier, facts, certs = target
    cert = copy.deepcopy(certs[0])
    cert["residual_paise"] = residual
    cert["reasons"] = [
        {"code": "ROUNDING", "rows": [cert["target"]["fact_id"]], "paise": abs(residual)}
    ]
    verdict = verifier.verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "2_sum_is_exact"


def test_a_rounding_reason_cannot_excuse_a_sum_that_is_simply_wrong(target):
    """The residual is allowed; it still has to be the difference."""
    verifier, facts, certs = target
    cert = copy.deepcopy(certs[0])
    cert["terms"].pop()
    cert["residual_paise"] = 1
    cert["reasons"] = [
        {"code": "ROUNDING", "rows": [cert["target"]["fact_id"]], "paise": 1}
    ]
    verdict = verifier.verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "2_sum_is_exact"


def test_a_true_sum_is_still_accepted_with_a_residual_of_nothing(target):
    verifier, facts, certs = target
    cert = copy.deepcopy(certs[0])
    cert["residual_paise"] = 0
    assert verifier.verify(cert).accepted


def test_a_reason_that_misstates_its_own_amount_is_refused(target):
    """Check 5 re-derives the paise from the rows, so a reason cannot
    quietly carry a number of its own."""
    verifier, facts, certs = target
    rows = [
        fact_id
        for fact_id, fact in facts.items()
        if fact.kind == "recon_payment" and fact.field("fee")
    ]
    assert rows
    problem = verifier.check_reason(
        {"code": "FEE_ON_REFUND", "rows": [rows[0]], "paise": 999_999}
    )
    assert problem


def test_an_orphan_claim_about_a_payment_that_has_an_order_is_refused(target):
    verifier, facts, certs = target
    rows = [
        fact_id
        for fact_id, fact in facts.items()
        if fact.kind == "recon_payment" and fact.key("order_id")
    ]
    assert rows
    problem = verifier.check_reason(
        {"code": "ORPHAN_PAYMENT", "rows": [rows[0]], "paise": 1}
    )
    assert problem and "not an orphan" in problem
