"""The fact store keeps facts and decisions, and notices tampering."""

from __future__ import annotations

from sqlalchemy import update

from store import open_store
from store.db import row_hash
from store.schema import TABLES


def test_facts_round_trip(loaded):
    fact = loaded.fact("bank:BNK-0001")
    assert fact is not None
    assert fact.source == "bank"
    assert fact.file == "bank_statement.csv"
    assert fact.row_no == 1
    assert fact.amount_paise > 0
    assert fact.field("amount") == fact.amount_paise


def test_unknown_fact_is_none_not_a_guess(loaded):
    assert loaded.fact("payment:pay_999999") is None


def test_facts_can_be_filtered_by_source_and_kind(loaded):
    payments = loaded.facts(source="payment")
    refunds = loaded.facts(kind="recon_refund")
    assert payments and all(f.kind == "payment" for f in payments)
    assert all(f.source == "recon" for f in refunds)


def test_row_hash_is_stable_and_order_independent():
    first = {"a": "1", "b": "2"}
    second = {"b": "2", "a": "1"}
    assert row_hash(first) == row_hash(second)
    assert row_hash(first) != row_hash({"a": "1", "b": "3"})


def test_audit_chain_detects_an_edited_entry():
    store = open_store("sqlite+pysqlite:///:memory:")
    store.audit("verifier", "accepted", "CERT-0001", {"paise": 100})
    store.audit("verifier", "accepted", "CERT-0002", {"paise": 200})
    assert store.audit_chain_is_intact()

    table = TABLES["audit_log"]
    with store.engine.begin() as conn:
        conn.execute(
            update(table).where(table.c.subject == "CERT-0001").values(detail={"paise": 1})
        )
    assert not store.audit_chain_is_intact()


def test_bulk_audit_chains_the_same_way():
    one = open_store("sqlite+pysqlite:///:memory:")
    many = open_store("sqlite+pysqlite:///:memory:")
    entries = [("verifier", "accepted", f"CERT-{i:04d}", {"n": i}) for i in range(5)]
    for entry in entries:
        one.audit(*entry)
    many.audit_many(entries)
    assert [e["entry_hash"] for e in one.audit_entries()] == [
        e["entry_hash"] for e in many.audit_entries()
    ]
    assert many.audit_chain_is_intact()
