"""The fact store's schema.

One database, six tables, nothing clever. It runs on SQLite by default so
anyone can clone the repo and reconcile a batch with no server, and on
PostgreSQL 16 by setting CLOSEPROOF_DB_URL. The SQL is portable between
the two: integers for money, JSON for the parts that vary.

Money is always an integer number of paise.
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

METADATA = MetaData()

# Every row of every input file becomes one fact that remembers exactly
# where it came from, so a certificate can point at it and the verifier can
# check it has not changed.
facts = Table(
    "facts",
    METADATA,
    Column("fact_id", String(64), primary_key=True),
    Column("source", String(16), nullable=False),      # order|payment|recon|bank
    Column("file", String(64), nullable=False),
    Column("row_no", Integer, nullable=False),
    Column("row_hash", String(64), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("occurred_at", DateTime, nullable=True),
    Column("fields", JSON, nullable=False),   # signed amounts a term may use
    Column("keys", JSON, nullable=False),     # natural keys and labels
    Index("ix_facts_source_kind", "source", "kind"),
)

# Accepted links between facts, each tied to one certificate.
matches = Table(
    "matches",
    METADATA,
    Column("match_id", String(32), primary_key=True),
    Column("link", String(32), nullable=False),
    Column("left_fact", String(64), nullable=False),
    Column("right_fact", String(64), nullable=False),
    Column("cert_id", String(32), nullable=False),
    Column("tier", String(16), nullable=False),
    Index("ix_matches_left", "left_fact"),
    Index("ix_matches_right", "right_fact"),
)

# The equation, its terms, which tier proposed it, and the verifier's result.
certificates = Table(
    "certificates",
    METADATA,
    Column("cert_id", String(32), primary_key=True),
    Column("claim", Text, nullable=False),
    Column("link", String(32), nullable=False),
    Column("target_fact", String(64), nullable=False),
    Column("target_paise", BigInteger, nullable=False),
    Column("terms", JSON, nullable=False),
    Column("reasons", JSON, nullable=False),
    Column("proposed_by", String(32), nullable=False),
    Column("tier", String(16), nullable=False),
    Column("date_window_days", Integer, nullable=False, default=0),
    Column("verdict", String(16), nullable=False),      # ACCEPTED|REJECTED
    Column("failed_check", String(64), nullable=True),
    Column("detail", Text, nullable=True),
    Index("ix_certificates_verdict", "verdict"),
)

# Reason code, rows involved, paise, suggested action, status.
exceptions = Table(
    "exceptions",
    METADATA,
    Column("exc_id", String(32), primary_key=True),
    Column("status", String(16), nullable=False),  # DIAGNOSED|UNEXPLAINED|AMBIGUOUS
    Column("reason_code", String(40), nullable=False),
    Column("paise", BigInteger, nullable=False),
    Column("rows", JSON, nullable=False),
    Column("explanation", Text, nullable=False),
    Column("suggested_action", Text, nullable=False),
    Column("cert_id", String(32), nullable=True),
    Column("link", String(32), nullable=True),
    Index("ix_exceptions_reason", "reason_code"),
)

# Learned rules, their backtest score and whether they are on.
# Written by the rule learner in phase 6; the table exists from the start so
# the match engine can read it without a schema change.
rules = Table(
    "rules",
    METADATA,
    Column("rule_id", String(32), primary_key=True),
    Column("link", String(32), nullable=False),
    Column("body", JSON, nullable=False),
    Column("source", String(16), nullable=False),      # config|learned
    Column("backtest_score", Integer, nullable=True),
    Column("enabled", Boolean, nullable=False, default=True),
)

# Every decision, each entry storing the hash of the one before it.
audit_log = Table(
    "audit_log",
    METADATA,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("at", DateTime, nullable=False),
    Column("actor", String(32), nullable=False),
    Column("action", String(32), nullable=False),
    Column("subject", String(64), nullable=False),
    Column("detail", JSON, nullable=False),
    Column("prev_hash", String(64), nullable=False),
    Column("entry_hash", String(64), nullable=False),
)

# One row per reconciliation run, so a report can be found again.
runs = Table(
    "runs",
    METADATA,
    Column("run_id", String(32), primary_key=True),
    Column("batch_dir", Text, nullable=False),
    Column("started_at", DateTime, nullable=False),
    Column("finished_at", DateTime, nullable=True),
    Column("totals", JSON, nullable=True),
)

TABLES = {
    "facts": facts,
    "matches": matches,
    "certificates": certificates,
    "exceptions": exceptions,
    "rules": rules,
    "audit_log": audit_log,
    "runs": runs,
}
