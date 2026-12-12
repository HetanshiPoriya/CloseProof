"""The answer key must add up, and it must agree with the files.

These tests re-derive the sums from the written CSVs, so they would
catch a generator that quietly recorded a problem it did not plant.
"""

from __future__ import annotations

from collections import defaultdict


def _recon_net_by_settlement(batch) -> dict[str, int]:
    net: dict[str, int] = defaultdict(int)
    for row in batch.recon:
        if int(row["on_hold"]):
            continue
        net[row["settlement_id"]] += int(row["credit"]) - int(row["debit"])
    return dict(net)


def test_every_bank_credit_adds_up(answer_key):
    """ledger expected - fee - GST + planted deltas == the credit."""
    for bank_id, record in answer_key["bank_credits"].items():
        predicted = (
            record["ledger_expected_paise"]
            - record["expected_fee_paise"]
            - record["expected_tax_paise"]
            + record["planted_delta_paise"]
        )
        assert predicted == record["credit_paise"], bank_id


def test_planted_deltas_match_the_recorded_total(answer_key):
    for bank_id, record in answer_key["bank_credits"].items():
        total = sum(item["delta_paise"] for item in record["planted"])
        assert total == record["planted_delta_paise"], bank_id


def test_gap_is_books_minus_bank(answer_key):
    for bank_id, record in answer_key["bank_credits"].items():
        assert (
            record["gap_paise"]
            == record["ledger_expected_paise"] - record["credit_paise"]
        ), bank_id


def test_credits_match_the_recon_report_except_for_planted_rounding(batch, answer_key):
    nets = _recon_net_by_settlement(batch)
    for bank_id, record in answer_key["bank_credits"].items():
        rounding = sum(
            item["extra"]["offset_paise"]
            for item in record["planted"]
            if item["code"] == "ROUNDING"
        )
        expected = nets[record["settlement_id"]] + rounding
        assert record["credit_paise"] == expected, bank_id


def test_bank_credits_are_the_bank_statement_credits(batch, answer_key):
    """Bank line N in file order is BNK-000N in the key."""
    credits = [row for row in batch.bank if int(row["credit_paise"]) > 0]
    by_id = {}
    for index, row in enumerate(batch.bank, start=1):
        by_id[f"BNK-{index:04d}"] = row
    for bank_id, record in answer_key["bank_credits"].items():
        assert int(by_id[bank_id]["credit_paise"]) == record["credit_paise"]
        assert by_id[bank_id]["txn_date"] == record["settled_at"]
    assert len(credits) >= len(answer_key["bank_credits"])


def test_unrelated_bank_lines_are_listed_as_such(batch, answer_key):
    razorpay_ids = set(answer_key["bank_credits"])
    other_ids = set(answer_key["non_razorpay_bank_lines"])
    assert not razorpay_ids & other_ids
    for index, row in enumerate(batch.bank, start=1):
        if f"BNK-{index:04d}" in other_ids:
            assert "RAZORPAY" not in row["narration"].upper()


def test_orphan_payments_have_no_order(batch, answer_key):
    order_ids = {row["order_id"] for row in batch.orders}
    by_payment = {row["payment_id"]: row for row in batch.payments}
    assert answer_key["orphans"]
    for payment_id in answer_key["orphans"]:
        assert by_payment[payment_id]["order_id"] == ""
    for row in batch.payments:
        if row["order_id"]:
            assert row["order_id"] in order_ids


def test_duplicate_orders_share_a_receipt_and_amount(batch, answer_key):
    by_order = {row["order_id"]: row for row in batch.orders}
    assert answer_key["duplicate_orders"]
    for record in answer_key["duplicate_orders"]:
        twin = by_order[record["order_id"]]
        original = by_order[record["duplicate_of"]]
        assert twin["receipt"] == original["receipt"] == record["receipt"]
        assert twin["amount_paise"] == original["amount_paise"]


def test_held_rows_pay_nothing_now_and_are_released_later(batch, answer_key):
    held = {
        entity
        for record in answer_key["bank_credits"].values()
        for entity in record["held_rows"]
    }
    rows = {row["entity_id"]: row for row in batch.recon}
    for entity_id in held:
        assert int(rows[entity_id]["credit"]) == 0
        assert int(rows[entity_id]["on_hold"]) == 1
        assert f"{entity_id}-rel" in rows


def test_totals_agree_with_the_files(batch, answer_key):
    totals = answer_key["totals"]
    assert totals["orders"] == len(batch.orders)
    assert totals["payments"] == len(batch.payments)
    assert totals["recon_rows"] == len(batch.recon)
    assert totals["bank_lines"] == len(batch.bank)
    assert totals["gross_sales_paise"] == sum(
        int(row["amount_paise"]) for row in batch.orders
    )


def test_hard_batch_also_adds_up(hard_batch):
    for bank_id, record in hard_batch.key["bank_credits"].items():
        predicted = (
            record["ledger_expected_paise"]
            - record["expected_fee_paise"]
            - record["expected_tax_paise"]
            + record["planted_delta_paise"]
        )
        assert predicted == record["credit_paise"], bank_id
