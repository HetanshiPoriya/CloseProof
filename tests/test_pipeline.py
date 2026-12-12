"""End to end: `make run` on a planted batch."""

from __future__ import annotations

import csv
import json

from outputs.writer import EXCEPTION_COLUMNS


def test_the_run_accepts_everything_the_engine_proposed(run):
    assert run.report.proposals > 0
    assert run.report.rejected == 0
    assert run.report.accepted == run.report.proposals


def test_all_three_links_are_matched(run):
    """The three matching links, plus the detective's own: a certified
    explanation of why the books and the bank differ is a certificate like
    any other, and goes through the same gate."""
    assert set(run.report.matches_by_link) == {
        "order->payment",
        "payment->settlement_line",
        "settlement->bank_credit",
        "ledger->bank_credit",
    }
    assert all(count > 0 for count in run.report.matches_by_link.values())


def test_most_work_is_done_by_tier_one(run):
    tiers = run.report.matches_by_tier
    assert tiers["tier1"] > tiers["tier2"]
    assert tiers["tier3"] == 0          # phase 3


def test_every_match_has_an_accepted_certificate(run):
    accepted = {c["cert_id"] for c in run.store.certificates(verdict="ACCEPTED")}
    for match in run.matches:
        assert match["cert_id"] in accepted


def test_no_fact_is_used_twice_in_one_link(run):
    """Across certificates, that is. Inside one certificate a settlement
    line appears three times on purpose: its amount, its fee and its
    GST."""
    seen: dict[tuple[str, str], str] = {}
    for cert in run.store.certificates(verdict="ACCEPTED"):
        ids = {cert["target_fact"]} | {t["fact_id"] for t in cert["terms"]}
        for fact_id in sorted(ids):
            key = (cert["link"], fact_id)
            assert key not in seen, (key, cert["cert_id"], seen[key])
            seen[key] = cert["cert_id"]


def test_the_audit_log_has_an_entry_per_decision_and_is_intact(run):
    entries = run.store.audit_entries()
    decisions = [e for e in entries if e["actor"] == "verifier"]
    assert len(decisions) == run.report.proposals
    assert run.store.audit_chain_is_intact()
    assert run.report.audit_chain_intact


def test_every_journal_entry_balances(run):
    assert run.journal
    for entry in run.journal:
        assert entry.debits == entry.credits
        assert entry.debits > 0


def test_a_journal_entry_books_the_fee_and_the_gst_separately(run):
    accounts = {
        line.account for entry in run.journal for line in entry.lines
    }
    assert "Bank" in accounts
    assert "Razorpay clearing (payments minus refunds)" in accounts
    assert "Payment gateway fees" in accounts
    assert "GST input tax credit" in accounts


def test_the_exception_queue_is_written_in_both_formats(run):
    rows = list(csv.DictReader((run.out / "exceptions.csv").open(encoding="utf-8")))
    items = json.loads((run.out / "exceptions.json").read_text(encoding="utf-8"))
    assert len(rows) == len(items) == len(run.queue.items)
    assert list(rows[0]) == EXCEPTION_COLUMNS


def test_every_exception_says_what_to_do_about_it(run):
    for item in run.queue.items:
        assert item.explanation.strip()
        assert item.suggested_action.strip()
        assert item.rows
        assert item.status in ("DIAGNOSED", "UNEXPLAINED", "AMBIGUOUS")


def test_unknowns_are_listed_not_hidden(run):
    unknowns = run.queue.unknowns
    assert len(unknowns) == run.report.unknowns
    for item in unknowns:
        assert item.status in ("UNEXPLAINED", "AMBIGUOUS")


def test_the_run_report_is_written_and_complete(run):
    report = json.loads((run.out / "run_report.json").read_text(encoding="utf-8"))
    for field in (
        "records",
        "facts",
        "accepted",
        "rejected",
        "exceptions_by_reason",
        "unknowns",
        "money",
        "records_per_second",
        "llm_calls",
    ):
        assert field in report
    assert report["llm_calls"] == 0        # phase 2 uses no AI at all
    assert report["bad_rows"] == []


def test_certificates_and_the_audit_log_are_written(run):
    certificates = json.loads((run.out / "certificates.json").read_text(encoding="utf-8"))
    audit = json.loads((run.out / "audit_log.json").read_text(encoding="utf-8"))
    assert len(certificates) == run.report.proposals
    assert len(audit) >= run.report.proposals
    for cert in certificates:
        assert cert["verdict"] in ("ACCEPTED", "REJECTED")
        for term in cert["terms"]:
            assert set(term) == {"fact_id", "field", "sign"}


def test_money_in_the_report_adds_up(run):
    money = run.report.money
    assert money["certified_paise"] <= money["bank_credited_paise"]
    assert money["certified_paise"] > 0


def test_running_twice_gives_the_same_answer(small_batch, tmp_path):
    from tests.conftest import reconcile_batch  # noqa: PLC0415

    first = reconcile_batch(small_batch, tmp_path / "a")
    second = reconcile_batch(small_batch, tmp_path / "b")
    assert first.report.accepted == second.report.accepted
    assert [m["cert_id"] for m in first.matches] == [
        m["cert_id"] for m in second.matches
    ]
    assert [i.to_record() for i in first.queue.items] == [
        i.to_record() for i in second.queue.items
    ]
    first.store.close()
    second.store.close()
