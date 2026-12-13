"""The Q&A answers from certificates, or does not answer."""

from __future__ import annotations

import pytest

from common.money import rupees
from detective.llm import FakeLLM
from qa import Answerable, ask, parse, ungrounded_amounts
from qa.ask import ANSWERED, NO_CERTIFICATE, SEVERAL, UNCLEAR
from qa.wording import check, reword


@pytest.fixture(scope="module")
def view(run) -> Answerable:
    return Answerable(run.store)


@pytest.fixture(scope="module")
def credit_cert(view: Answerable) -> dict:
    for cert in view.certificates():
        if cert["link"] == "settlement->bank_credit" and cert["verdict"] == "ACCEPTED":
            return cert
    pytest.skip("this batch has no settled bank credit")


# ------------------------------------------------------------ reading a question


def test_an_amount_is_read_as_money():
    asked = parse("why did I get 4,88,200 instead of 5,00,000?")
    assert asked.amounts_paise == (48_820_000, 50_000_000)


def test_a_bare_small_number_is_a_count_not_money():
    assert parse("why are there 3 payments on this?").amounts_paise == ()


def test_a_date_is_read_both_ways():
    assert parse("what came in on 2026-12-05?").on.isoformat() == "2026-12-05"
    assert parse("what came in on 5 Dec 2026?").on.isoformat() == "2026-12-05"


def test_a_row_name_is_read():
    assert "pay_0015" in parse("what about pay_0015?").references
    assert "CERT-0001" in parse("explain CERT-0001").references


def test_a_question_with_nothing_to_look_up_is_refused(view: Answerable):
    assert ask(view, "how are you today?").status == UNCLEAR


# ------------------------------------------------------------ answering


def test_a_certificate_id_is_answered_from_that_certificate(
    view: Answerable, credit_cert: dict
):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    assert answer.status == ANSWERED
    assert answer.cert_ids == [credit_cert["cert_id"]]
    assert credit_cert["claim"] in answer.text


def test_an_amount_finds_its_certificate(view: Answerable, credit_cert: dict):
    answer = ask(view, f"why did I get {rupees(int(credit_cert['target_paise']))}?")
    assert answer.status in (ANSWERED, SEVERAL)
    assert credit_cert["cert_id"] in answer.cert_ids


def test_an_amount_no_certificate_covers_is_not_answered(view: Answerable):
    answer = ask(view, "why did I get 9,99,99,999.99 on 2026-12-05?")
    assert answer.status == NO_CERTIFICATE
    assert "No certificate covers" in answer.text


def test_every_answer_only_contains_amounts_from_its_certificate(view: Answerable):
    """The whole promise, over every accepted certificate in the run."""
    checked = 0
    for cert in view.certificates():
        if cert["verdict"] != "ACCEPTED":
            continue
        answer = ask(view, f"explain {cert['cert_id']}")
        if not answer.answered:
            continue
        assert ungrounded_amounts(answer.text, answer.grounded_paise) == [], (
            f"{cert['cert_id']} answer mentions money the certificate cannot "
            f"account for: {answer.text}"
        )
        checked += 1
    assert checked > 10


def test_an_answer_names_the_certificate_it_stands_on(view: Answerable, credit_cert: dict):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    assert credit_cert["cert_id"] in answer.text
    assert answer.to_json()["cert_ids"] == [credit_cert["cert_id"]]


# ------------------------------------------------------------ the grounding gate


def test_the_gate_catches_an_invented_amount():
    assert ungrounded_amounts("you were paid INR 48,820.00", {50_000_00}) == ["48,820.00"]


def test_the_gate_lets_the_certificates_own_amount_through():
    assert ungrounded_amounts("you were paid INR 48,820.00", {4_882_000}) == []


def test_the_gate_is_not_fooled_by_dates_ids_or_counts():
    text = "on 2026-12-05 pay_0015 and CERT-0001 cost 18% of 3 payments"
    assert ungrounded_amounts(text, set()) == []


def test_zero_is_never_an_invention():
    assert ungrounded_amounts("the fee was INR 0.00", set()) == []


# ------------------------------------------------------------ the model's wording


def test_a_model_that_invents_an_amount_is_refused(view: Answerable, credit_cert: dict):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    rewrite = reword(
        answer,
        FakeLLM(f"{credit_cert['cert_id']}: the bank paid you INR 9,99,999.00."),
    )
    assert not rewrite.used
    assert "cannot account for" in rewrite.refused_because
    assert rewrite.text == answer.text


def test_a_model_that_drops_the_certificate_id_is_refused(
    view: Answerable, credit_cert: dict
):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    rewrite = reword(answer, FakeLLM("Your money arrived and everything balanced."))
    assert not rewrite.used
    assert "does not name" in rewrite.refused_because


def test_a_faithful_rewrite_is_allowed(view: Answerable, credit_cert: dict):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    plain = (
        f"{credit_cert['cert_id']}: the bank paid you INR "
        f"{rupees(int(credit_cert['target_paise']))} for this settlement."
    )
    rewrite = reword(answer, FakeLLM(plain))
    assert rewrite.used
    assert rewrite.text == plain


def test_with_no_model_the_plain_answer_stands(view: Answerable, credit_cert: dict):
    answer = ask(view, f"explain {credit_cert['cert_id']}")
    rewrite = reword(answer, None)
    assert not rewrite.used
    assert rewrite.text == answer.text


def test_a_model_that_is_unreachable_costs_nothing(view: Answerable, credit_cert: dict):
    class Broken(FakeLLM):
        def _fake(self, prompt: str) -> str:
            raise RuntimeError("the model is down")

    answer = ask(view, f"explain {credit_cert['cert_id']}")
    rewrite = reword(answer, Broken("unused"))
    assert not rewrite.used
    assert rewrite.text == answer.text
