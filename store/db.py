"""Opening and using the fact store.

SQLite by default, PostgreSQL when CLOSEPROOF_DB_URL points at one. The
store holds no business logic: it stores facts and decisions, and answers
questions about them.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from sqlalchemy import create_engine, delete, func, insert, select, update
from sqlalchemy.engine import Engine

from .schema import METADATA, TABLES

DEFAULT_URL = "sqlite+pysqlite:///closeproof.db"
GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class Fact:
    """One row of one input file, as the rest of CloseProof sees it."""

    fact_id: str
    source: str
    file: str
    row_no: int
    row_hash: str
    kind: str
    amount_paise: int
    occurred_at: datetime | None
    fields: dict[str, int]
    keys: dict[str, Any]

    def field(self, name: str) -> int | None:
        """The paise value a certificate term may point at."""
        value = self.fields.get(name)
        return None if value is None else int(value)

    def key(self, name: str) -> Any:
        return self.keys.get(name)

    @property
    def occurred_on(self):
        return None if self.occurred_at is None else self.occurred_at.date()


def _row_to_fact(row) -> Fact:
    mapping = row._mapping
    return Fact(
        fact_id=mapping["fact_id"],
        source=mapping["source"],
        file=mapping["file"],
        row_no=mapping["row_no"],
        row_hash=mapping["row_hash"],
        kind=mapping["kind"],
        amount_paise=int(mapping["amount_paise"]),
        occurred_at=mapping["occurred_at"],
        fields=dict(mapping["fields"] or {}),
        keys=dict(mapping["keys"] or {}),
    )


def row_hash(values: Sequence[str] | dict[str, Any]) -> str:
    """A stable hash of a source row, so the verifier can tell if it moved."""
    if isinstance(values, dict):
        payload = json.dumps(values, sort_keys=True, separators=(",", ":"))
    else:
        payload = "\x1f".join("" if v is None else str(v) for v in values)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class FactStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    # ------------------------------------------------------------- lifecycle

    def create(self) -> None:
        METADATA.create_all(self.engine)

    def truncate(self) -> None:
        """Empty every table, keeping the schema. One batch per run."""
        with self.engine.begin() as conn:
            for name in (
                "matches",
                "certificates",
                "exceptions",
                "audit_log",
                "facts",
                "runs",
                "rules",
            ):
                conn.execute(delete(TABLES[name]))

    def close(self) -> None:
        self.engine.dispose()

    def __enter__(self) -> "FactStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ----------------------------------------------------------------- facts

    def add_facts(self, rows: Iterable[dict]) -> int:
        rows = list(rows)
        if not rows:
            return 0
        with self.engine.begin() as conn:
            conn.execute(insert(TABLES["facts"]), rows)
        return len(rows)

    def fact(self, fact_id: str) -> Fact | None:
        table = TABLES["facts"]
        with self.engine.connect() as conn:
            row = conn.execute(
                select(table).where(table.c.fact_id == fact_id)
            ).first()
        return None if row is None else _row_to_fact(row)

    def facts(self, source: str | None = None, kind: str | None = None) -> list[Fact]:
        table = TABLES["facts"]
        query = select(table)
        if source is not None:
            query = query.where(table.c.source == source)
        if kind is not None:
            query = query.where(table.c.kind == kind)
        query = query.order_by(table.c.file, table.c.row_no)
        with self.engine.connect() as conn:
            return [_row_to_fact(row) for row in conn.execute(query)]

    def count_facts(self) -> int:
        with self.engine.connect() as conn:
            return int(
                conn.execute(select(func.count()).select_from(TABLES["facts"])).scalar_one()
            )

    # ---------------------------------------------------------- certificates

    def add_certificate(self, record: dict) -> None:
        self.add_certificates([record])

    def add_certificates(self, records: Iterable[dict]) -> None:
        records = list(records)
        if not records:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(TABLES["certificates"]), records)

    def certificates(self, verdict: str | None = None) -> list[dict]:
        table = TABLES["certificates"]
        query = select(table)
        if verdict is not None:
            query = query.where(table.c.verdict == verdict)
        with self.engine.connect() as conn:
            return [dict(row._mapping) for row in conn.execute(query.order_by(table.c.cert_id))]

    def certificate(self, cert_id: str) -> dict | None:
        table = TABLES["certificates"]
        with self.engine.connect() as conn:
            row = conn.execute(select(table).where(table.c.cert_id == cert_id)).first()
        return None if row is None else dict(row._mapping)

    # --------------------------------------------------------------- matches

    def add_match(self, record: dict) -> None:
        self.add_matches([record])

    def add_matches(self, records: Iterable[dict]) -> None:
        records = list(records)
        if not records:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(TABLES["matches"]), records)

    def matches(self, link: str | None = None) -> list[dict]:
        table = TABLES["matches"]
        query = select(table)
        if link is not None:
            query = query.where(table.c.link == link)
        with self.engine.connect() as conn:
            return [dict(row._mapping) for row in conn.execute(query.order_by(table.c.match_id))]

    # ------------------------------------------------------------ exceptions

    def add_exception(self, record: dict) -> None:
        self.add_exceptions([record])

    def add_exceptions(self, records: Iterable[dict]) -> None:
        records = list(records)
        if not records:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(TABLES["exceptions"]), records)

    def exceptions(self) -> list[dict]:
        table = TABLES["exceptions"]
        with self.engine.connect() as conn:
            return [
                dict(row._mapping)
                for row in conn.execute(select(table).order_by(table.c.exc_id))
            ]

    # --------------------------------------------------------------- rules

    def add_rules(self, records: Iterable[dict]) -> None:
        records = list(records)
        if not records:
            return
        with self.engine.begin() as conn:
            conn.execute(insert(TABLES["rules"]), records)

    def rules(self, enabled_only: bool = True) -> list[dict]:
        table = TABLES["rules"]
        query = select(table)
        if enabled_only:
            query = query.where(table.c.enabled.is_(True))
        with self.engine.connect() as conn:
            return [dict(row._mapping) for row in conn.execute(query.order_by(table.c.rule_id))]

    # ------------------------------------------------------------ audit log

    def audit(self, actor: str, action: str, subject: str, detail: dict) -> str:
        """Append one entry, chained to the hash of the entry before it."""
        table = TABLES["audit_log"]
        at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        with self.engine.begin() as conn:
            previous = conn.execute(
                select(table.c.entry_hash).order_by(table.c.seq.desc()).limit(1)
            ).scalar()
            prev_hash = previous or GENESIS_HASH
            entry_hash = hashlib.sha256(
                json.dumps(
                    {
                        "prev": prev_hash,
                        "actor": actor,
                        "action": action,
                        "subject": subject,
                        "detail": detail,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                    default=str,
                ).encode("utf-8")
            ).hexdigest()
            conn.execute(
                insert(table),
                [
                    {
                        "at": at,
                        "actor": actor,
                        "action": action,
                        "subject": subject,
                        "detail": detail,
                        "prev_hash": prev_hash,
                        "entry_hash": entry_hash,
                    }
                ],
            )
        return entry_hash

    def audit_many(self, entries: Iterable[tuple[str, str, str, dict]]) -> int:
        """Append many entries in one transaction, chaining each to the last.

        One decision is still one entry: this only saves a round trip per
        entry, which matters when a batch makes a thousand decisions.
        """
        entries = list(entries)
        if not entries:
            return 0
        table = TABLES["audit_log"]
        at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        with self.engine.begin() as conn:
            prev_hash = (
                conn.execute(
                    select(table.c.entry_hash).order_by(table.c.seq.desc()).limit(1)
                ).scalar()
                or GENESIS_HASH
            )
            rows = []
            for actor, action, subject, detail in entries:
                entry_hash = hashlib.sha256(
                    json.dumps(
                        {
                            "prev": prev_hash,
                            "actor": actor,
                            "action": action,
                            "subject": subject,
                            "detail": detail,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                        default=str,
                    ).encode("utf-8")
                ).hexdigest()
                rows.append(
                    {
                        "at": at,
                        "actor": actor,
                        "action": action,
                        "subject": subject,
                        "detail": detail,
                        "prev_hash": prev_hash,
                        "entry_hash": entry_hash,
                    }
                )
                prev_hash = entry_hash
            conn.execute(insert(table), rows)
        return len(rows)

    def audit_entries(self) -> list[dict]:
        table = TABLES["audit_log"]
        with self.engine.connect() as conn:
            return [
                dict(row._mapping)
                for row in conn.execute(select(table).order_by(table.c.seq))
            ]

    def audit_chain_is_intact(self) -> bool:
        """Recompute every link. If anyone edited an old entry, this is False."""
        prev = GENESIS_HASH
        for entry in self.audit_entries():
            expected = hashlib.sha256(
                json.dumps(
                    {
                        "prev": prev,
                        "actor": entry["actor"],
                        "action": entry["action"],
                        "subject": entry["subject"],
                        "detail": entry["detail"],
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                    default=str,
                ).encode("utf-8")
            ).hexdigest()
            if entry["prev_hash"] != prev or entry["entry_hash"] != expected:
                return False
            prev = entry["entry_hash"]
        return True

    # ------------------------------------------------------------------ runs

    def start_run(self, run_id: str, batch_dir: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                insert(TABLES["runs"]),
                [
                    {
                        "run_id": run_id,
                        "batch_dir": batch_dir,
                        "started_at": datetime.now(timezone.utc).replace(
                            tzinfo=None, microsecond=0
                        ),
                    }
                ],
            )

    def runs(self) -> list[dict]:
        """Every run against this store, oldest first, with its totals."""
        table = TABLES["runs"]
        with self.engine.connect() as conn:
            rows = conn.execute(select(table).order_by(table.c.started_at))
            out = []
            for row in rows:
                record = dict(row._mapping)
                record["started_at"] = (
                    None if record["started_at"] is None else str(record["started_at"])
                )
                record["finished_at"] = (
                    None if record["finished_at"] is None else str(record["finished_at"])
                )
                record["totals"] = dict(record["totals"] or {})
                out.append(record)
            return out

    def finish_run(self, run_id: str, totals: dict) -> None:
        table = TABLES["runs"]
        with self.engine.begin() as conn:
            conn.execute(
                update(table)
                .where(table.c.run_id == run_id)
                .values(
                    finished_at=datetime.now(timezone.utc).replace(
                        tzinfo=None, microsecond=0
                    ),
                    totals=totals,
                )
            )


def open_store(url: str | None = None, fresh: bool = False) -> FactStore:
    """Open the fact store. `fresh` empties it first: one batch per run."""
    url = url or os.environ.get("CLOSEPROOF_DB_URL") or DEFAULT_URL
    if url.startswith("sqlite") and ":memory:" not in url:
        path = url.split("///", 1)[-1]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, future=True)
    store = FactStore(engine)
    store.create()
    if fresh:
        store.truncate()
    return store
