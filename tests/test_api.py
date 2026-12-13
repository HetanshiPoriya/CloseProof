"""The API shows what a run proved, and cannot change it."""

from __future__ import annotations

import pytest

fastapi = pytest.importorskip("fastapi", reason="the API needs the web extra")
from fastapi.testclient import TestClient      # noqa: E402

from api.app import create_app                 # noqa: E402


@pytest.fixture(scope="module")
def client(run) -> TestClient:
    url = str(run.store.engine.url)
    return TestClient(create_app(db_url=url))


@pytest.fixture(scope="module")
def a_certificate(client: TestClient) -> dict:
    page = client.get("/certificates", params={"verdict": "ACCEPTED", "limit": 1}).json()
    assert page["items"], "the run produced no accepted certificates"
    return page["items"][0]


# ------------------------------------------------------------------ health


def test_health_reports_the_store_it_is_reading(client: TestClient):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["certificates"] > 0
    assert body["audit_chain_intact"] is True


def test_the_report_is_the_runs_own_summary(client: TestClient, run):
    body = client.get("/report").json()
    assert body["run_id"]
    assert body["totals"]["facts"] == run.report.facts


# ------------------------------------------------------------ certificates


def test_certificates_page_and_filter(client: TestClient):
    first = client.get("/certificates", params={"limit": 5}).json()
    assert first["limit"] == 5 and len(first["items"]) <= 5
    second = client.get("/certificates", params={"limit": 5, "offset": 5}).json()
    assert {c["cert_id"] for c in first["items"]} != {
        c["cert_id"] for c in second["items"]
    }
    only = client.get("/certificates", params={"link": "order->payment"}).json()
    assert {c["link"] for c in only["items"]} == {"order->payment"}


def test_a_certificate_carries_the_row_behind_every_term(
    client: TestClient, a_certificate: dict
):
    body = client.get(f"/certificates/{a_certificate['cert_id']}").json()
    assert body["terms"], "a certificate with no terms proves nothing"
    for term in body["terms"]:
        assert term["file"], "a term must say which file its row is in"
        assert term["row_no"] >= 1
        assert len(term["row_hash"]) == 64
        assert term["amount_inr"]


def test_every_accepted_certificate_the_api_shows_actually_balances(
    client: TestClient,
):
    """The API resolves the amounts itself, so this is a second opinion
    on the verifier rather than a copy of its answer."""
    page = client.get(
        "/certificates", params={"verdict": "ACCEPTED", "limit": 200}
    ).json()
    checked = 0
    for item in page["items"]:
        body = client.get(f"/certificates/{item['cert_id']}").json()
        assert body["balances"], (
            f"{item['cert_id']} does not balance: terms total "
            f"{body['terms_total_paise']} against a target of {body['target_paise']}"
        )
        checked += 1
    assert checked > 10


def test_an_unknown_certificate_is_a_404(client: TestClient):
    assert client.get("/certificates/CERT-999999").status_code == 404


# -------------------------------------------------------------- exceptions


def test_exceptions_filter_by_reason_and_status(client: TestClient):
    page = client.get("/exceptions", params={"limit": 200}).json()
    assert page["total"] >= 1
    code = page["items"][0]["reason_code"]
    only = client.get("/exceptions", params={"reason_code": code}).json()
    assert {e["reason_code"] for e in only["items"]} == {code}


def test_the_unknowns_endpoint_is_the_honest_list(client: TestClient):
    page = client.get("/unknowns").json()
    assert set(e["status"] for e in page["items"]) <= {"UNEXPLAINED", "AMBIGUOUS"}
    assert page["total"] == len(page["items"])


def test_every_exception_suggests_something_to_do(client: TestClient):
    page = client.get("/exceptions", params={"limit": 500}).json()
    for item in page["items"]:
        assert item["explanation"].strip()
        assert item["suggested_action"].strip()
        assert item["amount_inr"]


# ------------------------------------------------------------------- audit


def test_the_audit_chain_is_shown_and_intact(client: TestClient):
    body = client.get("/audit", params={"limit": 3}).json()
    assert body["intact"] is True
    assert body["total"] >= 1
    for entry in body["entries"]:
        assert len(entry["entry_hash"]) == 64
        assert len(entry["prev_hash"]) == 64


# ------------------------------------------------------------------- rules


def test_learned_rules_say_what_happened_to_each(client: TestClient):
    for rule in client.get("/rules/learned").json():
        assert rule["status"] in ("live", "shadow", "retired")
        assert rule["why"].strip()


# --------------------------------------------------------------------- Q&A


def test_asking_about_a_certificate_answers_from_it(
    client: TestClient, a_certificate: dict
):
    body = client.post(
        "/ask", json={"question": f"explain {a_certificate['cert_id']}"}
    ).json()
    assert body["answered"] is True
    assert body["cert_ids"] == [a_certificate["cert_id"]]


def test_asking_about_money_no_certificate_covers_is_refused(client: TestClient):
    body = client.post("/ask", json={"question": "why did I get 9,99,99,999.99?"}).json()
    assert body["answered"] is False
    assert body["status"] == "NO_CERTIFICATE"


def test_an_empty_question_is_rejected_before_it_reaches_the_store(client: TestClient):
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_with_no_model_the_wording_is_the_plain_answer(
    client: TestClient, a_certificate: dict
):
    body = client.post(
        "/ask",
        json={"question": f"explain {a_certificate['cert_id']}", "reword": True},
    ).json()
    assert body["wording"]["used"] is False
    assert body["wording"]["text"] == body["text"]


# ------------------------------------------------------------ read-only-ness


def test_the_api_offers_no_way_to_change_a_fact(client: TestClient):
    """Every route is a GET, except the Q&A, which writes nothing."""
    paths = client.get("/openapi.json").json()["paths"]
    writable = {
        path: sorted(methods)
        for path, methods in paths.items()
        if set(methods) - {"get"}
    }
    assert writable == {"/ask": ["post"]}
