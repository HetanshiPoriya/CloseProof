"""Every row is validated before it becomes a fact."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ingest import load_batch
from ingest.schemas import BankRow, OrderRow, PaymentRow, ReconRow
from store import open_store


def test_money_with_a_decimal_point_is_refused():
    with pytest.raises(ValidationError):
        OrderRow(
            order_id="order_0001",
            receipt="RCPT-1",
            created_at="2026-10-01T10:00:00",
            amount_paise="1000.50",
            status="paid",
        )


def test_unknown_recon_type_is_refused():
    with pytest.raises(ValidationError):
        ReconRow(
            entity_id="x",
            type="mystery",
            debit="0",
            credit="0",
            amount="0",
            fee="0",
            tax="0",
            on_hold="0",
            settled_at="2026-10-06",
            settlement_id="setl_0001",
            settlement_utr="UTR",
            payment_id="",
            order_id="",
            dispute_id="",
        )


def test_on_hold_must_be_a_flag():
    with pytest.raises(ValidationError):
        ReconRow(
            entity_id="x",
            type="payment",
            debit="0",
            credit="0",
            amount="0",
            fee="0",
            tax="0",
            on_hold="7",
            settled_at="2026-10-06",
            settlement_id="setl_0001",
            settlement_utr="UTR",
            payment_id="",
            order_id="",
            dispute_id="",
        )


def test_an_extra_column_is_refused():
    with pytest.raises(ValidationError):
        BankRow(
            txn_date="2026-10-06",
            value_date="2026-10-06",
            narration="NEFT",
            ref_no="X",
            credit_paise="100",
            debit_paise="0",
            surprise="?",
        )


def test_blank_optional_text_becomes_none():
    row = PaymentRow(
        payment_id="pay_0001",
        order_id="",
        amount_paise="100",
        method="upi",
        card_type="",
        card_network="",
        international="false",
        captured_at="2026-10-01T10:00:00",
    )
    assert row.order_id is None
    assert row.card_type is None
    assert row.international is False


def test_every_input_row_becomes_one_fact(small_batch, loaded):
    rows = (
        len(small_batch.orders)
        + len(small_batch.payments)
        + len(small_batch.recon)
        + len(small_batch.bank)
    )
    assert loaded.count_facts() == rows


def test_bank_lines_are_numbered_by_position(small_batch, loaded):
    for index, row in enumerate(small_batch.bank, start=1):
        fact = loaded.fact(f"bank:BNK-{index:04d}")
        assert fact is not None
        assert fact.amount_paise == max(
            int(row["credit_paise"]), int(row["debit_paise"])
        )


def test_recon_facts_carry_every_field_a_term_may_use(loaded):
    for fact in loaded.facts(kind="recon_payment"):
        for name in ("amount", "fee", "tax", "debit", "credit", "net"):
            assert fact.field(name) is not None
        assert fact.field("net") == fact.field("amount") - fact.field("fee") - fact.field("tax")


def test_a_bad_row_is_reported_not_guessed_at(small_batch, tmp_path):
    batch = tmp_path / "broken"
    batch.mkdir()
    for name in ("orders.csv", "payments.csv", "settlement_recon.csv", "bank_statement.csv"):
        (batch / name).write_text(
            (small_batch.out / name).read_text(encoding="utf-8"), encoding="utf-8"
        )
    lines = (batch / "orders.csv").read_text(encoding="utf-8").splitlines()
    parts = lines[1].split(",")
    parts[3] = "1000.75"
    lines[1] = ",".join(parts)
    (batch / "orders.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    report = load_batch(store, batch)
    assert len(report.bad_rows) == 1
    assert report.bad_rows[0]["file"] == "orders.csv"
    assert "whole paise" in report.bad_rows[0]["errors"][0]


def test_a_directory_without_the_files_is_refused(tmp_path):
    store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
    with pytest.raises(FileNotFoundError):
        load_batch(store, tmp_path)
