"""The five input files must look like a real shop's exports."""

from __future__ import annotations

import pytest

from generator.models import (
    BANK_COLUMNS,
    ORDER_COLUMNS,
    PAYMENT_COLUMNS,
    RECON_COLUMNS,
)

MONEY_COLUMNS = {
    "orders.csv": ["amount_paise"],
    "payments.csv": ["amount_paise"],
    "settlement_recon.csv": ["debit", "credit", "amount", "fee", "tax"],
    "bank_statement.csv": ["credit_paise", "debit_paise"],
}


@pytest.mark.parametrize(
    "name,columns",
    [
        ("orders.csv", ORDER_COLUMNS),
        ("payments.csv", PAYMENT_COLUMNS),
        ("settlement_recon.csv", RECON_COLUMNS),
        ("bank_statement.csv", BANK_COLUMNS),
    ],
)
def test_columns_are_exactly_as_documented(batch, name, columns):
    header = (batch.out / name).read_text(encoding="utf-8").splitlines()[0]
    assert header.split(",") == columns


@pytest.mark.parametrize("name", list(MONEY_COLUMNS))
def test_money_is_always_whole_paise(batch, name):
    for row in batch.rows(name):
        for column in MONEY_COLUMNS[name]:
            value = row[column]
            assert "." not in value, (name, column, value)
            int(value)


def test_files_use_lf_endings(batch):
    for name in ("orders.csv", "payments.csv", "settlement_recon.csv"):
        assert b"\r\n" not in (batch.out / name).read_bytes()


def test_recon_payment_rows_follow_the_settlement_formula(batch):
    for row in batch.recon:
        if row["type"] != "payment" or int(row["on_hold"]):
            continue
        amount, fee, tax = int(row["amount"]), int(row["fee"]), int(row["tax"])
        assert int(row["credit"]) == amount - fee - tax
        assert int(row["debit"]) == 0


def test_refund_and_dispute_rows_are_debits(batch):
    for row in batch.recon:
        if row["type"] == "refund" or row["dispute_id"]:
            assert int(row["debit"]) > 0
            assert int(row["credit"]) == 0


def test_every_recon_row_carries_its_settlement_and_utr(batch):
    for row in batch.recon:
        assert row["settlement_id"]
        assert row["settlement_utr"]
        assert row["settled_at"]


def test_payments_point_at_real_orders_or_nothing(batch):
    order_ids = {row["order_id"] for row in batch.orders}
    for row in batch.payments:
        assert row["order_id"] in order_ids or row["order_id"] == ""


def test_card_fields_are_only_set_for_cards(batch):
    for row in batch.payments:
        if row["method"] == "card":
            assert row["card_type"]
            assert row["card_network"]
        else:
            assert row["card_type"] == ""
            assert row["card_network"] == ""


def test_bank_lines_are_in_date_order(batch):
    dates = [row["txn_date"] for row in batch.bank]
    assert dates == sorted(dates)


def test_bank_lines_are_a_credit_or_a_debit_never_both(batch):
    for row in batch.bank:
        credit, debit = int(row["credit_paise"]), int(row["debit_paise"])
        assert (credit > 0) != (debit > 0)


def test_settlement_dates_are_working_days(batch, answer_key):
    from generator.bankcal import BankCalendar
    from datetime import date

    cal = BankCalendar.load()
    for record in answer_key["bank_credits"].values():
        assert cal.is_working_day(date.fromisoformat(record["settled_at"]))


def test_hard_difficulty_garbles_bank_text(hard_batch):
    garbled = [
        item
        for record in hard_batch.key["bank_credits"].values()
        for item in record["planted"]
        if item["code"] == "NARRATION_GARBLED"
    ]
    assert garbled
    utrs = {item["extra"]["utr"] for item in garbled}
    narrations = " | ".join(row["narration"] for row in hard_batch.bank)
    assert any(utr not in narrations for utr in utrs)
