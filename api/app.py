"""The FastAPI app.

One dependency - the fact store of the last run - and a handful of read
endpoints over it. The only endpoint that takes a body is the Q&A, and
that one writes nothing either: it answers from certificates or says it
cannot.

The endpoint worth reading is /certificates/{cert_id}. It returns the
claim with every term's amount looked up from the fact row it points at,
plus that row's file, line number and hash, so a judge can open the CSV
and check the arithmetic by hand. That is what "proves every match" has
to mean to be worth anything.
"""

from __future__ import annotations

from typing import Iterator

from fastapi import Body, Depends, FastAPI, HTTPException, Query

from common.money import rupees
from detective.llm import LLM
from learn.ledger import Ledger
from qa.ask import ask as ask_question
from qa.index import Answerable
from qa.wording import reword
from store.db import FactStore, open_store

from .models import (
    Answer as AnswerOut,
)
from .models import (
    Audit,
    AuditEntry,
    Certificate,
    Certificates,
    Exception_,
    Exceptions,
    Health,
    LearnedRule,
    Question,
    Term,
)

TITLE = "CloseProof"
DESCRIPTION = """Reconciliation that proves every match, and says
"I do not know" when it cannot.

Every amount is integer paise, with a rupee string beside it for reading.
Nothing here can change a fact: the API shows what a run proved, and
where each number came from.
"""
MAX_PAGE = 1000


def create_app(db_url: str | None = None) -> FastAPI:
    """The app, with its store fixed at startup.

    `db_url` is here so the tests can point the app at a store they built
    themselves rather than at whatever the last run left on disk.
    """
    app = FastAPI(title=TITLE, description=DESCRIPTION, version="0.1.0")
    app.state.db_url = db_url

    def store() -> Iterator[FactStore]:
        opened = open_store(app.state.db_url)
        try:
            yield opened
        finally:
            opened.close()

    def view(db: FactStore = Depends(store)) -> Answerable:
        return Answerable(db)

    # ------------------------------------------------------------ health

    @app.get("/health", response_model=Health, tags=["run"])
    def health(db: FactStore = Depends(store)) -> Health:
        return Health(
            status="ok",
            certificates=len(db.certificates()),
            exceptions=len(db.exceptions()),
            audit_chain_intact=db.audit_chain_is_intact(),
            database=str(db.engine.url),
        )

    @app.get("/report", tags=["run"])
    def report(db: FactStore = Depends(store)) -> dict:
        """The last run's one-page summary, as the run itself wrote it."""
        runs = db.runs()
        if not runs:
            raise HTTPException(404, "no run has finished against this store yet")
        return runs[-1]

    # ------------------------------------------------------ certificates

    @app.get("/certificates", response_model=Certificates, tags=["certificates"])
    def certificates(
        db: FactStore = Depends(store),
        verdict: str | None = Query(None, description="ACCEPTED or REJECTED"),
        link: str | None = Query(None, description="order->payment, and so on"),
        tier: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=MAX_PAGE),
    ) -> Certificates:
        items = db.certificates(verdict=verdict)
        if link:
            items = [c for c in items if c["link"] == link]
        if tier:
            items = [c for c in items if c["tier"] == tier]
        window = items[offset : offset + limit]
        return Certificates(
            total=len(items),
            offset=offset,
            limit=limit,
            items=[_thin(c) for c in window],
        )

    @app.get(
        "/certificates/{cert_id}", response_model=Certificate, tags=["certificates"]
    )
    def certificate(cert_id: str, v: Answerable = Depends(view)) -> Certificate:
        """One certificate with every term's amount looked up from its row."""
        cert = v.certificate(cert_id)
        if cert is None:
            raise HTTPException(404, f"no certificate {cert_id} in this store")
        return _full(v, cert)

    # --------------------------------------------------------- exceptions

    @app.get("/exceptions", response_model=Exceptions, tags=["exceptions"])
    def exceptions(
        db: FactStore = Depends(store),
        reason_code: str | None = None,
        status: str | None = Query(None, description="DIAGNOSED, UNEXPLAINED, AMBIGUOUS"),
        min_paise: int = Query(0, ge=0),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=MAX_PAGE),
    ) -> Exceptions:
        items = db.exceptions()
        if reason_code:
            items = [e for e in items if e["reason_code"] == reason_code]
        if status:
            items = [e for e in items if e["status"] == status]
        if min_paise:
            items = [e for e in items if abs(int(e["paise"])) >= min_paise]
        window = items[offset : offset + limit]
        return Exceptions(
            total=len(items),
            offset=offset,
            limit=limit,
            items=[_exception(e) for e in window],
        )

    @app.get("/unknowns", response_model=Exceptions, tags=["exceptions"])
    def unknowns(db: FactStore = Depends(store)) -> Exceptions:
        """What this run could not prove, in full. The honest list."""
        items = [
            e for e in db.exceptions() if e["status"] in ("UNEXPLAINED", "AMBIGUOUS")
        ]
        return Exceptions(
            total=len(items), offset=0, limit=len(items) or 1,
            items=[_exception(e) for e in items],
        )

    # -------------------------------------------------------------- audit

    @app.get("/audit", response_model=Audit, tags=["audit"])
    def audit(
        db: FactStore = Depends(store),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=MAX_PAGE),
    ) -> Audit:
        entries = db.audit_entries()
        window = entries[offset : offset + limit]
        return Audit(
            intact=db.audit_chain_is_intact(),
            total=len(entries),
            entries=[
                AuditEntry(
                    seq=int(e["seq"]),
                    actor=e["actor"],
                    action=e["action"],
                    subject=e["subject"],
                    at=None if e.get("at") is None else str(e["at"]),
                    detail=e.get("detail") or {},
                    entry_hash=e["entry_hash"],
                    prev_hash=e["prev_hash"],
                )
                for e in window
            ],
        )

    # -------------------------------------------------------------- rules

    @app.get("/rules/learned", response_model=list[LearnedRule], tags=["rules"])
    def learned_rules() -> list[LearnedRule]:
        """Rules CloseProof proposed for itself, and what happened to each."""
        ledger = Ledger.load()
        out = []
        for key in sorted(ledger.entries):
            entry = ledger.entries[key]
            if entry.retired:
                status, why = "retired", entry.retired_because
            elif entry.enabled:
                status, why = "live", f"promoted on {entry.enabled_on}"
            else:
                status, why = (
                    "shadow",
                    f"{entry.clean_runs} clean backtest(s) so far",
                )
            out.append(
                LearnedRule(
                    rule_id=entry.rule_id,
                    kind=entry.kind,
                    status=status,
                    why=why,
                    clean_runs=entry.clean_runs,
                    cases_closed=entry.closed,
                    detail={"body": entry.body, "evidence": entry.evidence},
                )
            )
        return out

    # ---------------------------------------------------------------- Q&A

    @app.post("/ask", response_model=AnswerOut, tags=["qa"])
    def ask(
        question: Question = Body(
            ...,
            examples=[{"question": "Why did I get 48,820 on 5 Dec?", "reword": False}],
        ),
        v: Answerable = Depends(view),
    ) -> AnswerOut:
        """Answer from certificates, or say that none covers the question."""
        answer = ask_question(v, question.question)
        payload = answer.to_json()
        wording = None
        if question.reword:
            rewrite = reword(answer, LLM.from_env(cache_path=".cache/llm.json"))
            wording = rewrite.to_json()
        return AnswerOut(
            answered=answer.answered, wording=wording, **payload
        )

    return app


# ----------------------------------------------------------------- shaping


def _thin(cert: dict) -> Certificate:
    """A certificate without its amounts resolved: the list view."""
    return Certificate(
        cert_id=cert["cert_id"],
        claim=cert["claim"],
        link=cert["link"],
        tier=cert["tier"],
        proposed_by=cert["proposed_by"],
        verdict=cert["verdict"],
        failed_check=cert.get("failed_check"),
        detail=cert.get("detail"),
        target_fact=cert["target_fact"],
        target_paise=int(cert["target_paise"]),
        target_inr=rupees(int(cert["target_paise"])),
        residual_paise=int(cert.get("residual_paise", 0) or 0),
        date_window_days=int(cert.get("date_window_days", 0) or 0),
        reasons=list(cert.get("reasons") or []),
    )


def _full(view: Answerable, cert: dict) -> Certificate:
    """The same certificate with every term resolved to its row."""
    out = _thin(cert)
    terms = []
    for line in view.lines(cert):
        fact = view.fact(line.fact_id)
        terms.append(
            Term(
                fact_id=line.fact_id,
                field=line.field,
                sign=line.sign,
                paise=line.paise,
                amount_inr=rupees(line.paise),
                label=line.label,
                file=None if fact is None else fact.file,
                row_no=None if fact is None else fact.row_no,
                row_hash=None if fact is None else fact.row_hash,
            )
        )
    total = sum(t.sign * t.paise for t in terms)
    out.terms = terms
    out.terms_total_paise = total
    out.balances = total + out.residual_paise == out.target_paise
    return out


def _exception(exc: dict) -> Exception_:
    return Exception_(
        exc_id=exc["exc_id"],
        status=exc["status"],
        reason_code=exc["reason_code"],
        paise=int(exc["paise"]),
        amount_inr=rupees(int(exc["paise"])),
        rows=list(exc.get("rows") or []),
        explanation=exc["explanation"],
        suggested_action=exc["suggested_action"],
        cert_id=exc.get("cert_id"),
        link=exc.get("link"),
    )


app = create_app()
