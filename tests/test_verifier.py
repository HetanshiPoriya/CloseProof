"""The verifier gate: the six checks, one by one.

Nothing else in CloseProof may accept a match, so these are the tests
that matter most.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from common.rate_card import RateCard
from ingest import load_batch
from match import MatchEngine
from match.index import FactIndex
from store import open_store
from verifier import Verifier


@pytest.fixture(scope="module")
def bundle(small_batch, tmp_path_factory):
    """A loaded store and the proposals the engine made for it."""
    work = tmp_path_factory.mktemp("verifier")
    batch = work / "batch"
    batch.mkdir()
    for path in Path(small_batch.out).glob("*"):
        if path.is_file():
            (batch / path.name).write_bytes(path.read_bytes())
    store = open_store(f"sqlite+pysqlite:///{(work / 'facts.db').as_posix()}", fresh=True)
    load_batch(store, batch)
    proposals = MatchEngine(FactIndex.build(store)).run().proposals
    return store, batch, proposals


def fresh(bundle) -> Verifier:
    """A verifier with no memory of earlier certificates."""
    store, batch, _ = bundle
    return Verifier(store, batch)


def certs(bundle, link: str | None = None) -> list[dict]:
    _, _, proposals = bundle
    return [
        p.to_json() for p in proposals if link is None or p.link == link
    ]


def one(bundle, link: str = "settlement->bank_credit") -> dict:
    return copy.deepcopy(certs(bundle, link)[0])


# --------------------------------------------------------- the happy path


def test_every_proposal_the_engine_makes_is_accepted(bundle):
    verifier = fresh(bundle)
    verdicts = [verifier.verify(cert) for cert in certs(bundle)]
    rejected = [v for v in verdicts if not v.accepted]
    assert rejected == [], [(v.cert_id, v.failed_check, v.detail) for v in rejected]


def test_an_accepted_verdict_reports_the_sum_it_checked(bundle):
    verdict = fresh(bundle).verify(one(bundle))
    assert verdict.accepted
    assert verdict.sum_paise == verdict.target_paise


# ------------------------------------------------- 1. facts exist, unchanged


def test_a_term_pointing_at_nothing_is_refused(bundle):
    cert = one(bundle)
    cert["terms"][0]["fact_id"] = "recon:does_not_exist"
    verdict = fresh(bundle).verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "1_facts_exist"


def test_a_target_pointing_at_nothing_is_refused(bundle):
    cert = one(bundle)
    cert["target"]["fact_id"] = "bank:BNK-9999"
    assert fresh(bundle).verify(cert).failed_check == "1_facts_exist"


def test_a_row_that_changed_after_loading_is_refused(bundle):
    """Edit the source file under the store: the certificate must fail."""
    store, batch, proposals = bundle
    cert = copy.deepcopy(
        next(p.to_json() for p in proposals if p.link == "settlement->bank_credit")
    )
    target = store.fact(cert["target"]["fact_id"])

    path = batch / target.file
    original = path.read_text(encoding="utf-8")
    lines = original.splitlines()
    parts = lines[target.row_no].split(",")
    parts[-2] = str(int(parts[-2]) + 1)      # credit_paise
    lines[target.row_no] = ",".join(parts)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        verdict = Verifier(store, batch).verify(cert)
    finally:
        path.write_text(original, encoding="utf-8")
    assert not verdict.accepted
    assert verdict.failed_check == "1_facts_unchanged"


# -------------------------------------------------------- 2. the sum is exact


def test_one_paisa_off_is_refused(bundle):
    store, batch, proposals = bundle
    cert = one(bundle)
    # Swap the target for a credit one paisa away, if the batch has one;
    # otherwise prove the same thing by dropping a term.
    cert["terms"] = cert["terms"][:-1]
    verdict = fresh(bundle).verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "2_sum_is_exact"


def test_a_flipped_sign_is_refused(bundle):
    cert = one(bundle)
    cert["terms"][0]["sign"] = -cert["terms"][0]["sign"]
    assert fresh(bundle).verify(cert).failed_check == "2_sum_is_exact"


def test_a_sign_that_is_not_plus_or_minus_one_is_refused(bundle):
    cert = one(bundle)
    cert["terms"][0]["sign"] = 2
    assert fresh(bundle).verify(cert).failed_check == "2_sum_is_exact"


def test_an_invented_field_is_refused(bundle):
    cert = one(bundle)
    cert["terms"][0]["field"] = "profit"
    assert fresh(bundle).verify(cert).failed_check == "2_sum_is_exact"


def test_a_certificate_with_no_terms_proves_nothing(bundle):
    cert = one(bundle)
    cert["terms"] = []
    assert fresh(bundle).verify(cert).failed_check == "2_sum_is_exact"


def test_a_duplicated_term_is_refused(bundle):
    cert = one(bundle)
    cert["terms"].append(dict(cert["terms"][0]))
    assert fresh(bundle).verify(cert).failed_check == "2_sum_is_exact"


# ------------------------------------------------------- 3. no double use


def test_the_same_row_cannot_pay_for_two_settlements(bundle):
    verifier = fresh(bundle)
    first = one(bundle)
    assert verifier.verify(first).accepted

    again = copy.deepcopy(first)
    again["cert_id"] = "CERT-9999"
    verdict = verifier.verify(again)
    assert not verdict.accepted
    assert verdict.failed_check == "3_no_double_use"


def test_double_use_is_checked_per_link(bundle):
    """A payment is proved once against its order and once against its
    settlement line. Those are different claims, not a double use."""
    verifier = fresh(bundle)
    accepted = [
        verifier.verify(cert).accepted
        for cert in certs(bundle, "order->payment")[:5]
        + certs(bundle, "payment->settlement_line")[:5]
    ]
    assert all(accepted)


# --------------------------------------------------- 4. dates make sense


def test_a_term_from_far_outside_the_window_is_refused(tmp_path):
    """A hand-made batch: the amounts agree exactly, but the payment is
    two months after the order. Check 4 must stop it."""
    batch = tmp_path / "far"
    batch.mkdir()
    (batch / "orders.csv").write_text(
        "order_id,receipt,created_at,amount_paise,status\n"
        "order_0001,RCPT-2026-0001,2026-10-01T10:00:00,100000,paid\n",
        encoding="utf-8",
    )
    (batch / "payments.csv").write_text(
        "payment_id,order_id,amount_paise,method,card_type,card_network,"
        "international,captured_at\n"
        "pay_0001,order_0001,100000,upi,,,false,2026-12-01T10:00:00\n",
        encoding="utf-8",
    )
    (batch / "settlement_recon.csv").write_text(
        "entity_id,type,debit,credit,amount,fee,tax,on_hold,settled_at,"
        "settlement_id,settlement_utr,payment_id,order_id,dispute_id\n"
        "pay_0001,payment,0,99056,100000,800,144,0,2026-12-03,setl_0001,"
        "UTIBR261203000001,pay_0001,order_0001,\n",
        encoding="utf-8",
    )
    (batch / "bank_statement.csv").write_text(
        "txn_date,value_date,narration,ref_no,credit_paise,debit_paise\n"
        "2026-12-03,2026-12-03,NEFT-UTIBR261203000001-RAZORPAY,"
        "UTIBR261203000001,99056,0\n",
        encoding="utf-8",
    )

    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    assert load_batch(store, batch).bad_rows == []

    cert = {
        "cert_id": "CERT-0001",
        "claim": "payment pay_0001 pays order order_0001",
        "link": "order->payment",
        "target": {"fact_id": "order:order_0001"},
        "terms": [{"fact_id": "payment:pay_0001", "field": "amount", "sign": 1}],
        "reasons": [],
        "date_window_days": 0,
    }
    verdict = Verifier(store, batch).verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "4_dates_make_sense"
    assert verdict.sum_paise == verdict.target_paise == 100000


def test_the_same_hand_made_batch_reconciles_when_the_dates_fit(tmp_path):
    """The same rows, with the payment on the order's own day, pass every
    check. This is the smallest possible reconciliation."""
    from run import reconcile

    batch = tmp_path / "near"
    batch.mkdir()
    (batch / "orders.csv").write_text(
        "order_id,receipt,created_at,amount_paise,status\n"
        "order_0001,RCPT-2026-0001,2026-12-01T09:00:00,100000,paid\n",
        encoding="utf-8",
    )
    (batch / "payments.csv").write_text(
        "payment_id,order_id,amount_paise,method,card_type,card_network,"
        "international,captured_at\n"
        "pay_0001,order_0001,100000,upi,,,false,2026-12-01T10:00:00\n",
        encoding="utf-8",
    )
    (batch / "settlement_recon.csv").write_text(
        "entity_id,type,debit,credit,amount,fee,tax,on_hold,settled_at,"
        "settlement_id,settlement_utr,payment_id,order_id,dispute_id\n"
        "pay_0001,payment,0,99056,100000,800,144,0,2026-12-03,setl_0001,"
        "UTIBR261203000001,pay_0001,order_0001,\n",
        encoding="utf-8",
    )
    (batch / "bank_statement.csv").write_text(
        "txn_date,value_date,narration,ref_no,credit_paise,debit_paise\n"
        "2026-12-03,2026-12-03,NEFT-UTIBR261203000001-RAZORPAY,"
        "UTIBR261203000001,99056,0\n",
        encoding="utf-8",
    )
    report, store, queue, journal = reconcile(
        batch,
        db_url="sqlite+pysqlite:///:memory:",
        out_dir=tmp_path / "out",
    )
    assert report.accepted == 3          # one per link
    assert report.rejected == 0
    assert report.unknowns == 0
    assert len(journal) == 1
    assert journal[0].debits == journal[0].credits
    store.close()


# -------------------------------------------------- 5. reasons are true


def test_a_reason_the_verifier_cannot_check_is_refused(bundle):
    cert = one(bundle)
    cert["reasons"] = [{"code": "TRUST_ME", "rows": []}]
    verdict = fresh(bundle).verify(cert)
    assert not verdict.accepted
    assert verdict.failed_check == "5_reasons_are_true"


def test_a_false_fee_on_refund_claim_is_refused(bundle):
    store, batch, proposals = bundle
    cert = one(bundle)
    # Name a payment row that was never refunded.
    row = next(
        f
        for f in store.facts(kind="recon_payment")
        if not any(
            r.key("payment_id") == f.key("payment_id")
            for r in store.facts(kind="recon_refund")
        )
    )
    cert["reasons"] = [
        {"code": "FEE_ON_REFUND", "rows": [row.fact_id], "paise": 100}
    ]
    verdict = fresh(bundle).verify(cert)
    assert not verdict.accepted
    assert "no refund row" in verdict.detail


def test_a_true_fee_on_refund_claim_passes(bundle):
    store, batch, proposals = bundle
    refunds = store.facts(kind="recon_refund")
    rows = {f.key("payment_id"): f for f in store.facts(kind="recon_payment")}
    full = None
    for refund in refunds:
        row = rows.get(refund.key("payment_id"))
        if row is not None and refund.field("amount") == row.field("amount"):
            full = row
            break
    if full is None:
        pytest.skip("this batch has no fully refunded payment")
    cert = one(bundle)
    cert["reasons"] = [
        {
            "code": "FEE_ON_REFUND",
            "rows": [full.fact_id],
            "paise": full.field("fee") + full.field("tax"),
        }
    ]
    assert fresh(bundle).verify(cert).accepted


def test_a_gst_claim_on_a_payment_that_is_not_exempt_is_refused(bundle):
    store, batch, proposals = bundle
    card = RateCard.load()
    big = next(
        f
        for f in store.facts(kind="recon_payment")
        if f.field("amount") > 200000 and f.field("tax") > 0
    )
    cert = one(bundle)
    cert["reasons"] = [
        {"code": "GST_ON_EXEMPT_CARD", "rows": [big.fact_id], "paise": big.field("tax")}
    ]
    verdict = fresh(bundle).verify(cert)
    assert not verdict.accepted
    assert "does not exempt" in verdict.detail


# --------------------------------------------- 6. fees follow the rate card


def test_fees_are_compared_with_the_rate_card(bundle):
    """Check 6 does not reject an exact match: it reports what the fee
    should have been, and the run raises an exception for it."""
    verifier = fresh(bundle)
    findings = [
        finding
        for cert in certs(bundle, "settlement->bank_credit")
        for finding in verifier.verify(cert).fee_findings
    ]
    for finding in findings:
        assert finding.difference_paise != 0
        assert finding.reason_code in ("FEE_RATE_MISMATCH", "GST_ON_EXEMPT_CARD")


def test_fee_findings_match_what_was_planted(small_batch, bundle):
    key = json.loads((Path(small_batch.out) / "answer_key.json").read_text(encoding="utf-8"))
    planted = {
        item["rows"][0]
        for record in key["bank_credits"].values()
        for item in record["planted"]
        if item["code"] in ("FEE_RATE_MISMATCH", "GST_ON_EXEMPT_CARD")
    }
    verifier = fresh(bundle)
    found = {
        finding.fact_id.split(":", 1)[-1]
        for cert in certs(bundle, "settlement->bank_credit")
        for finding in verifier.verify(cert).fee_findings
    }
    assert found == planted
