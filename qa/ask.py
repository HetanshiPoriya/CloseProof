"""Turning a question into an answer, or into an honest refusal.

The question is read for the three things a finance team puts in one:
an amount, a date, and the name of a row. Whatever it finds is used to
look up certificates, and the answer is assembled from the certificate
that was found. Nothing else is consulted, so a question we cannot tie
to a certificate gets "no certificate covers this" rather than a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from common.money import rupees

from .ground import AMOUNT, SAFE, to_paise
from .index import Answerable, Line

ANSWERED = "ANSWERED"
NO_CERTIFICATE = "NO_CERTIFICATE"
SEVERAL = "SEVERAL_MATCHES"
UNCLEAR = "QUESTION_NOT_UNDERSTOOD"

MONTHS = {
    m: i + 1
    for i, m in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split()
    )
}
# Row names as they appear in the files and in our own ids: pay_0015,
# CERT-0001, DIAG-0007, BNK-0002, and a bank UTR.
REFERENCE = re.compile(
    r"\b((?:pay|order|setl|rfnd|txn)_\d+|[A-Z]{3,8}-\d{2,6}|[A-Z0-9]{12,22})\b"
)
MOST = 5


@dataclass(frozen=True)
class Asked:
    """What we understood the question to be about."""

    amounts_paise: tuple[int, ...] = ()
    on: date | None = None
    references: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.amounts_paise or self.on or self.references)

    def to_json(self) -> dict:
        return {
            "amounts_paise": list(self.amounts_paise),
            "amounts_inr": [rupees(p) for p in self.amounts_paise],
            "on": None if self.on is None else self.on.isoformat(),
            "references": list(self.references),
        }


@dataclass
class Answer:
    """What the Q&A will say, and what it is standing on."""

    status: str
    text: str
    asked: Asked
    cert_ids: list[str] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    exceptions: list[dict] = field(default_factory=list)
    grounded_paise: set[int] = field(default_factory=set)
    alternatives: list[str] = field(default_factory=list)

    @property
    def answered(self) -> bool:
        return self.status == ANSWERED

    def to_json(self) -> dict:
        return {
            "status": self.status,
            "text": self.text,
            "asked": self.asked.to_json(),
            "cert_ids": self.cert_ids,
            "lines": [line.to_json() for line in self.lines],
            "exceptions": [
                {
                    "exc_id": e["exc_id"],
                    "reason_code": e["reason_code"],
                    "amount_inr": rupees(int(e["paise"])),
                    "explanation": e["explanation"],
                    "suggested_action": e["suggested_action"],
                }
                for e in self.exceptions
            ],
            "alternatives": self.alternatives,
        }


def parse(question: str, year: int | None = None) -> Asked:
    """Read an amount, a date and any row names out of the question."""
    refs = tuple(dict.fromkeys(REFERENCE.findall(question)))
    on = _date(question, year)
    masked = SAFE.sub(" ", question)
    if on is not None:
        masked = re.sub(r"\b\d{1,2}\b", " ", masked)
    amounts = []
    for token in AMOUNT.findall(masked):
        paise = to_paise(token)
        if paise is None:
            continue
        if "," not in token and "." not in token and paise < 100_000:
            continue      # a bare small number is a count, not money
        amounts.append(paise)
    return Asked(tuple(dict.fromkeys(amounts)), on, refs)


def _date(question: str, year: int | None) -> date | None:
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", question)
    if iso:
        return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
    worded = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\b|\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?\b",
        question,
    )
    if not worded:
        return None
    day = worded.group(1) or worded.group(4)
    name = (worded.group(2) or worded.group(3) or "")[:3].lower()
    if name not in MONTHS or day is None:
        return None
    found = re.search(r"\b(20\d{2})\b", question)
    use = int(found.group(1)) if found else year
    if use is None:
        return None
    try:
        return date(use, MONTHS[name], int(day))
    except ValueError:
        return None


def ask(view: Answerable, question: str, year: int | None = None) -> Answer:
    """Answer from certificates, or say that none covers the question."""
    asked = parse(question, year=year or _year_of(view))
    if asked.empty:
        return Answer(
            UNCLEAR,
            "I could not find an amount, a date or a row name in that "
            "question, so there is nothing for me to look up. Ask about an "
            "amount (\"why did I get 4,88,200 on 5 Dec?\"), a date, or a "
            "payment, settlement or certificate id.",
            asked,
        )

    found = _candidates(view, asked)
    if not found:
        return Answer(
            NO_CERTIFICATE,
            _nothing_found(view, asked),
            asked,
            exceptions=_near_exceptions(view, asked),
        )
    if len(found) > 1:
        return Answer(
            SEVERAL,
            f"{len(found)} certificates fit that question. Ask again with a "
            "row name or a date to pick one out. "
            + ", ".join(c["cert_id"] for c in found[:MOST]),
            asked,
            cert_ids=[c["cert_id"] for c in found[:MOST]],
            alternatives=[c["claim"] for c in found[:MOST]],
        )

    cert = found[0]
    lines = view.lines(cert)
    excs = view.exceptions_for_cert(cert["cert_id"]) or view.exceptions_for_rows(
        {cert["target_fact"]} | {t["fact_id"] for t in cert["terms"]}
    )
    return Answer(
        ANSWERED,
        _say(view, cert, lines, excs),
        asked,
        cert_ids=[cert["cert_id"]],
        lines=lines,
        exceptions=excs,
        grounded_paise=view.grounded_paise(cert, excs),
    )


def _year_of(view: Answerable) -> int | None:
    for cert in view.certificates():
        fact = view.fact(cert["target_fact"])
        if fact is not None and fact.occurred_on is not None:
            return fact.occurred_on.year
    return None


def _candidates(view: Answerable, asked: Asked) -> list[dict]:
    """Certificates that fit everything the question said, narrowing."""
    pools: list[list[dict]] = []
    for ref in asked.references:
        direct = view.certificate(ref)
        if direct is not None:
            return [direct]
        pools.append(view.by_reference(ref))
    for paise in asked.amounts_paise:
        pools.append(view.by_amount(paise))
    if asked.on is not None:
        pools.append(view.by_date(asked.on))
    pools = [p for p in pools if p]
    if not pools:
        return []
    keep = {c["cert_id"] for c in pools[0]}
    for pool in pools[1:]:
        narrowed = keep & {c["cert_id"] for c in pool}
        if narrowed:
            keep = narrowed
    by_id = {c["cert_id"]: c for pool in pools for c in pool}
    return [by_id[cid] for cid in sorted(keep)]


def _nothing_found(view: Answerable, asked: Asked) -> str:
    parts = []
    for paise in asked.amounts_paise:
        parts.append(f"INR {rupees(paise)}")
    if asked.on is not None:
        parts.append(f"on {asked.on.isoformat()}")
    for ref in asked.references:
        parts.append(ref)
    return (
        "No certificate covers " + ", ".join(parts) + ". That means this run "
        "either never saw that row, or saw it and could not prove anything "
        "about it - in which case it is in the exception queue below rather "
        "than matched. I will not answer from anything else."
    )


def _near_exceptions(view: Answerable, asked: Asked) -> list[dict]:
    out = []
    for exc in view.exceptions():
        if int(exc["paise"]) in asked.amounts_paise:
            out.append(exc)
            continue
        if any(ref.lower() in " ".join(exc.get("rows", [])).lower() for ref in asked.references):
            out.append(exc)
    return out[:MOST]


def _say(view: Answerable, cert: dict, lines: list[Line], excs: list[dict]) -> str:
    """The answer itself, assembled from the certificate's own terms."""
    target = int(cert["target_paise"])
    residual = int(cert.get("residual_paise", 0))
    plus = [l for l in lines if l.sign > 0]
    minus = [l for l in lines if l.sign < 0]
    rows = len({l.fact_id for l in lines})

    out = [
        f"{cert['claim']}, and the verifier accepted it ({cert['cert_id']}, "
        f"{cert['tier']}, {cert['proposed_by']})."
    ]
    out.append(
        f"INR {rupees(target)} is accounted for by {rows} row(s): "
        f"{len(plus)} term(s) added and {len(minus)} taken away."
    )
    charged = [l for l in minus if l.paise]
    if charged:
        out.append(
            "What was taken away: "
            + ", ".join(
                f"{l.field} on {l.label} INR {rupees(l.paise)}"
                for l in charged[:MOST]
            )
            + (f" and {len(charged) - MOST} more" if len(charged) > MOST else "")
            + f", INR {rupees(sum(l.paise for l in charged))} in all."
        )
    if residual:
        out.append(
            f"A rounding difference of {abs(residual)} paise is declared on "
            "the certificate; it is the only residual the verifier allows."
        )
    for exc in excs[:MOST]:
        out.append(
            f"{exc['reason_code']}: {exc['explanation']} "
            f"Suggested action: {exc['suggested_action']}"
        )
    if not excs:
        out.append("Nothing was left over on this one: the terms balance exactly.")
    return " ".join(out)
