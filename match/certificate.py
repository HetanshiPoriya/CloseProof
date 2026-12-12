"""What a tier hands to the verifier.

A term carries **no amount**. It says which field of which fact to use,
and with which sign. The verifier looks up every amount itself, so a tier
cannot smuggle a number past it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count

LINK_ORDER_PAYMENT = "order->payment"
LINK_PAYMENT_SETTLEMENT = "payment->settlement_line"
LINK_SETTLEMENT_BANK = "settlement->bank_credit"
LINKS = (LINK_ORDER_PAYMENT, LINK_PAYMENT_SETTLEMENT, LINK_SETTLEMENT_BANK)


@dataclass(frozen=True)
class Term:
    fact_id: str
    field: str
    sign: int

    def __post_init__(self) -> None:
        if self.sign not in (1, -1):
            raise ValueError(f"a term's sign must be 1 or -1, got {self.sign}")

    def to_json(self) -> dict:
        return {"fact_id": self.fact_id, "field": self.field, "sign": self.sign}


@dataclass
class Proposal:
    """A proposed certificate. The verifier decides whether it becomes one."""

    cert_id: str
    claim: str
    link: str
    target_fact: str
    terms: list[Term]
    proposed_by: str
    tier: str
    left_fact: str
    right_fact: str
    reasons: list[dict] = field(default_factory=list)
    date_window_days: int = 0
    detail: str = ""
    # A paisa the terms cannot reach. Only ROUNDING may claim one, and the
    # verifier checks that claim rather than taking it on trust.
    residual_paise: int = 0

    def to_json(self) -> dict:
        return {
            "cert_id": self.cert_id,
            "claim": self.claim,
            "link": self.link,
            "target": {"fact_id": self.target_fact},
            "terms": [t.to_json() for t in self.terms],
            "residual_paise": self.residual_paise,
            "reasons": list(self.reasons),
            "proposed_by": self.proposed_by,
            "tier": self.tier,
            "date_window_days": self.date_window_days,
        }

    @property
    def fact_ids(self) -> list[str]:
        return [self.target_fact] + [t.fact_id for t in self.terms]


@dataclass
class Leftover:
    """A case no tier could close, with the gap already in paise.

    In phase 2 these become honest unknowns. From phase 4 the gap
    detective takes them.
    """

    kind: str                 # what sort of case this is
    link: str
    rows: list[str]
    gap_paise: int
    note: str
    candidates: list[str] = field(default_factory=list)
    reason_code: str = "UNEXPLAINED"
    status: str = "UNEXPLAINED"

    def to_json(self) -> dict:
        return {
            "kind": self.kind,
            "link": self.link,
            "rows": list(self.rows),
            "gap_paise": self.gap_paise,
            "note": self.note,
            "candidates": list(self.candidates),
            "reason_code": self.reason_code,
            "status": self.status,
        }


class CertIds:
    """CERT-0001, CERT-0002, ... in the order they are proposed."""

    def __init__(self, prefix: str = "CERT") -> None:
        self._counter = count(1)
        self._prefix = prefix

    def next(self) -> str:
        return f"{self._prefix}-{next(self._counter):04d}"
