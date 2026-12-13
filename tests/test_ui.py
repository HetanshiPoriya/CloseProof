"""The dashboard shows the run, and shows it correctly."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from common.money import rupees
from ui.format import (
    audit_rows,
    balances,
    by_reason,
    exception_rows,
    headline,
    rule_rows,
    term_rows,
)


@dataclass(frozen=True)
class FakeLine:
    fact_id: str
    field: str
    sign: int
    paise: int
    label: str

    @property
    def signed_paise(self) -> int:
        return self.sign * self.paise


# ------------------------------------------------------------------ numbers


def test_the_headline_reads_from_the_runs_own_totals():
    report = {
        "totals": {
            "accepted": 1059,
            "proposals": 1059,
            "rejected": 0,
            "unknowns": 4,
            "money": {"certified_paise": 123456789, "bank_credited_paise": 123456789},
        }
    }
    labels = {label: value for label, value, _ in headline(report)}
    assert labels["Matches certified"] == "1,059"
    assert labels["Refused"] == "0"
    assert labels["Honest unknowns"] == "4"
    assert labels["Bank money certified"] == "INR 1,234,567.89"


def test_the_headline_survives_a_run_with_no_totals():
    assert len(headline({})) == 4


def test_the_equation_totals_the_terms_and_names_the_target():
    lines = [
        FakeLine("recon:pay_1", "amount", 1, 100_000, "pay_1"),
        FakeLine("recon:pay_1", "fee", -1, 1_800, "pay_1"),
        FakeLine("recon:pay_1", "tax", -1, 324, "pay_1"),
    ]
    rows = term_rows(lines, 97_876)
    assert rows[-2]["Row"] == "total"
    assert rows[-2]["paise"] == 97_876
    assert rows[-1]["Amount (INR)"] == rupees(97_876)
    assert balances(lines, 97_876)


def test_a_declared_rounding_paisa_shows_as_its_own_line():
    lines = [FakeLine("recon:pay_1", "amount", 1, 100_000, "pay_1")]
    rows = term_rows(lines, 100_001, residual_paise=1)
    assert any(row["Row"] == "rounding" for row in rows)
    assert balances(lines, 100_001, 1)
    assert not balances(lines, 100_001, 0)


def test_the_queue_puts_the_biggest_money_first():
    rows = exception_rows(
        [
            _exc("EXC-1", 500),
            _exc("EXC-2", 90_000),
            _exc("EXC-3", -120_000),
        ]
    )
    assert [r["Exception"] for r in rows] == ["EXC-3", "EXC-2", "EXC-1"]
    assert rows[0]["Amount (INR)"] == "1,200.00"


def test_reasons_are_counted_with_the_money_they_cover():
    rows = by_reason([_exc("EXC-1", 100, "ROUNDING"), _exc("EXC-2", 200, "ROUNDING"), _exc("EXC-3", 50, "ADJUSTMENT")])
    assert rows[0]["Reason"] == "ROUNDING"
    assert rows[0]["Cases"] == 2
    assert rows[0]["Amount (INR)"] == "3.00"


def test_every_queue_row_says_what_to_do():
    for row in exception_rows([_exc("EXC-1", 100)]):
        assert row["What to do"]
        assert row["What happened"]


def _exc(exc_id: str, paise: int, code: str = "ROUNDING") -> dict:
    return {
        "exc_id": exc_id,
        "status": "DIAGNOSED",
        "reason_code": code,
        "paise": paise,
        "rows": ["recon:pay_1"],
        "explanation": "something happened",
        "suggested_action": "do something",
        "cert_id": None,
    }


# -------------------------------------------------------------------- rules


def test_rules_show_their_status_and_why():
    from learn.ledger import LedgerEntry

    live = LedgerEntry("L-1", "outside_pattern", {}, {}, "2026-12-12", enabled=True, enabled_on="2026-12-13")
    retired = LedgerEntry("L-2", "match_rule", {}, {}, "2026-12-12", retired=True, retired_because="closed nothing")
    shadow = LedgerEntry("L-3", "outside_pattern", {}, {}, "2026-12-12", shadow_runs=[{"clean": True, "closed": 2}])
    rows = {r["Rule"]: r for r in rule_rows([live, retired, shadow])}
    assert rows["L-1"]["Status"] == "live"
    assert rows["L-2"]["Status"] == "retired" and "closed nothing" in rows["L-2"]["Why"]
    assert rows["L-3"]["Status"] == "shadow" and rows["L-3"]["Clean backtests"] == 1


def test_the_audit_table_shows_both_hashes():
    rows = audit_rows(
        [
            {
                "seq": 1,
                "at": "2026-12-13",
                "actor": "ingest",
                "action": "loaded",
                "subject": "batch",
                "entry_hash": "a" * 64,
                "prev_hash": "0" * 64,
            }
        ]
    )
    assert rows[0]["Entry hash"] == "a" * 12
    assert rows[0]["Previous"] == "0" * 12


# ------------------------------------------------------- the app itself runs


def test_every_screen_renders_against_a_real_run(run, monkeypatch):
    """Streamlit runs the script for each screen, so an exception on any
    of them fails here rather than in front of a judge."""
    pytest.importorskip("streamlit", reason="the dashboard needs the web extra")
    from streamlit.testing.v1 import AppTest

    from ui.format import SCREENS

    monkeypatch.setenv("CLOSEPROOF_DB_URL", str(run.store.engine.url))
    # An absolute path: some Streamlit versions resolve a relative one
    # against the calling file rather than the working directory, which
    # passed here and failed in CI.
    script = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")
    for screen in SCREENS:
        app = AppTest.from_file(script, default_timeout=120)
        app.run()
        assert not app.exception, f"{screen}: {[e.value for e in app.exception]}"
        app.sidebar.radio[0].set_value(screen).run()
        assert not app.exception, f"{screen}: {[e.value for e in app.exception]}"
