"""What the API promises to return.

Every amount goes out twice: as integer paise, which is what CloseProof
computes in, and as a rupee string, which is what a person reads. No
endpoint ever returns a float for money.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Health(BaseModel):
    status: str
    certificates: int
    exceptions: int
    audit_chain_intact: bool
    database: str


class Term(BaseModel):
    fact_id: str
    field: str
    sign: int
    paise: int
    amount_inr: str
    label: str
    file: str | None = None
    row_no: int | None = None
    row_hash: str | None = None


class Certificate(BaseModel):
    cert_id: str
    claim: str
    link: str
    tier: str
    proposed_by: str
    verdict: str
    failed_check: str | None = None
    detail: str | None = None
    target_fact: str
    target_paise: int
    target_inr: str
    residual_paise: int = 0
    date_window_days: int = 0
    reasons: list[dict] = Field(default_factory=list)
    terms: list[Term] = Field(default_factory=list)
    terms_total_paise: int = 0
    balances: bool = False


class Exception_(BaseModel):
    exc_id: str
    status: str
    reason_code: str
    paise: int
    amount_inr: str
    rows: list[str] = Field(default_factory=list)
    explanation: str
    suggested_action: str
    cert_id: str | None = None
    link: str | None = None


class Page(BaseModel):
    total: int
    offset: int
    limit: int


class Certificates(Page):
    items: list[Certificate]


class Exceptions(Page):
    items: list[Exception_]


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    reword: bool = False


class Answer(BaseModel):
    status: str
    text: str
    answered: bool
    cert_ids: list[str] = Field(default_factory=list)
    asked: dict = Field(default_factory=dict)
    lines: list[dict] = Field(default_factory=list)
    exceptions: list[dict] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    wording: dict | None = None


class AuditEntry(BaseModel):
    seq: int
    actor: str
    action: str
    subject: str
    at: str | None = None
    detail: dict = Field(default_factory=dict)
    entry_hash: str
    prev_hash: str


class Audit(BaseModel):
    intact: bool
    entries: list[AuditEntry]
    total: int


class LearnedRule(BaseModel):
    rule_id: str
    kind: str
    status: str
    why: str = ""
    clean_runs: int = 0
    cases_closed: int = 0
    detail: dict = Field(default_factory=dict)
