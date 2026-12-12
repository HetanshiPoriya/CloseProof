"""What the detective works on, and what it produces.

A `Case` is one gap: what the shop's books expected for a batch, what the
bank actually credited, and the rows in between. A `Candidate` is one
possible reason, with its exact paise and the terms that realise it in a
certificate. A `Finding` explains something that moved no money at all -
a late date, an unreadable description - and so cannot be part of a sum.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from store.db import Fact

# A term is (fact_id, field, sign); the verifier looks up the amount.
Term = tuple[str, str, int]


@dataclass
class Candidate:
    """One reason that could account for part of the gap."""

    code: str
    rows: list[str]
    paise: int                      # the figure a person should be told
    delta_paise: int                # what it does to (credit - expected)
    terms: list[Term]
    evidence: str
    confidence: str = "exact"       # exact | from_text
    source: str = "code"            # code | llm

    def to_reason(self) -> dict:
        return {
            "code": self.code,
            "rows": list(self.rows),
            "paise": self.paise,
        }

    def to_json(self) -> dict:
        return {
            **self.to_reason(),
            "delta_paise": self.delta_paise,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "source": self.source,
        }


@dataclass
class Finding:
    """An explanation that moves no money: a date, a description, a note."""

    code: str
    rows: list[str]
    paise: int
    evidence: str
    source: str = "code"

    def to_reason(self) -> dict:
        return {"code": self.code, "rows": list(self.rows), "paise": self.paise}

    def to_json(self) -> dict:
        return {**self.to_reason(), "evidence": self.evidence, "source": self.source}


@dataclass
class Case:
    """One settlement's gap: the books against the bank."""

    case_id: str
    settlement_id: str | None
    credit_fact: str | None
    credit_paise: int
    expected_paise: int             # what the books expect, from the orders
    baseline_terms: list[Term]
    rows: list[Fact] = field(default_factory=list)
    note: str = ""

    @property
    def gap_paise(self) -> int:
        """Expected money minus actual money. Positive means missing."""
        return self.expected_paise - self.credit_paise

    @property
    def to_explain_paise(self) -> int:
        """What the candidates must add up to, in credit terms."""
        return self.credit_paise - self.expected_paise

    @property
    def fingerprint(self) -> str:
        """A hash of the case, for caching an LLM answer on it."""
        payload = {
            "settlement": self.settlement_id,
            "credit": self.credit_fact,
            "credit_paise": self.credit_paise,
            "expected_paise": self.expected_paise,
            "rows": sorted(row.fact_id for row in self.rows),
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:16]

    def to_json(self) -> dict:
        return {
            "case_id": self.case_id,
            "settlement_id": self.settlement_id,
            "credit_fact": self.credit_fact,
            "credit_paise": self.credit_paise,
            "expected_paise": self.expected_paise,
            "gap_paise": self.gap_paise,
            "rows": [row.fact_id for row in self.rows],
            "fingerprint": self.fingerprint,
            "note": self.note,
        }
