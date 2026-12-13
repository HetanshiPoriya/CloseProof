"""What the Q&A is allowed to look at.

One wrapper over the fact store, with nothing in it that can produce a
number of its own: every amount it returns was read from a fact row, and
every claim it returns was signed by the verifier.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from common.money import rupees
from store.db import Fact, FactStore

from .ground import AMOUNT, SAFE, to_paise

ACCEPTED = "ACCEPTED"


def amounts_in(text: str) -> set[int]:
    """Every amount a sentence contains, read both as rupees and as paise.

    CloseProof's own sentences say "55665 paise" as readily as "INR
    556.65", so both readings are allowed.
    """
    out: set[int] = set()
    for token in AMOUNT.findall(SAFE.sub(" ", text or "")):
        paise = to_paise(token)
        if paise:
            out.add(paise)
        if "." not in token and "," not in token:
            out.add(int(token))
    return out


@dataclass(frozen=True)
class Line:
    """One term of a certificate, with its amount looked up."""

    fact_id: str
    field: str
    sign: int
    paise: int
    label: str

    @property
    def signed_paise(self) -> int:
        return self.sign * self.paise

    def to_json(self) -> dict:
        return {
            "fact_id": self.fact_id,
            "field": self.field,
            "sign": self.sign,
            "paise": self.paise,
            "amount_inr": rupees(self.paise),
            "label": self.label,
        }


class Answerable:
    """The certificates, exceptions and facts of the last run."""

    def __init__(self, store: FactStore) -> None:
        self.store = store

    # --- lookups -------------------------------------------------------

    @lru_cache(maxsize=4096)
    def fact(self, fact_id: str) -> Fact | None:
        return self.store.fact(fact_id)

    def certificate(self, cert_id: str) -> dict | None:
        return self.store.certificate(cert_id)

    def certificates(self) -> list[dict]:
        return self.store.certificates()

    def exceptions(self) -> list[dict]:
        return self.store.exceptions()

    def lines(self, cert: dict) -> list[Line]:
        """The certificate's terms with their amounts, read from the facts."""
        out: list[Line] = []
        for term in cert["terms"]:
            fact = self.fact(term["fact_id"])
            paise = 0 if fact is None else (fact.field(term["field"]) or 0)
            out.append(
                Line(
                    fact_id=term["fact_id"],
                    field=term["field"],
                    sign=int(term["sign"]),
                    paise=int(paise),
                    label=self.label(term["fact_id"]),
                )
            )
        return out

    def label(self, fact_id: str) -> str:
        """A name a person would recognise for a row."""
        fact = self.fact(fact_id)
        if fact is None:
            return fact_id
        for name in ("payment_id", "order_id", "settlement_id", "utr", "ref_no"):
            value = fact.key(name)
            if value:
                return str(value)
        return fact_id

    # --- the amounts a certificate is allowed to mention ----------------

    def grounded_paise(self, cert: dict, excs: list[dict] | None = None) -> set[int]:
        """Every amount an answer about this certificate may contain.

        `excs` are the exceptions the answer actually cites, which is not
        always the same as the exceptions filed against the certificate:
        a fee problem is filed against the row, not the match.
        """
        allowed = {int(cert["target_paise"]), abs(int(cert.get("residual_paise", 0)))}
        for line in self.lines(cert):
            allowed.add(line.paise)
            allowed.add(abs(line.signed_paise))
        lines = self.lines(cert)
        total = sum(line.signed_paise for line in lines)
        allowed.add(abs(total))
        # Subtotals an answer may legitimately add up for the reader.
        allowed.add(sum(l.paise for l in lines if l.sign > 0))
        allowed.add(sum(l.paise for l in lines if l.sign < 0))
        allowed.add(abs(int(cert["target_paise"]) - total))
        for exc in self.exceptions_for_cert(cert["cert_id"]) + list(excs or []):
            allowed.add(abs(int(exc["paise"])))
            # The explanation was written by the verifier from the rate
            # card and the rows, so the amounts in it and in the action it
            # suggests are already proved; quoting them invents nothing.
            allowed |= amounts_in(exc["explanation"])
            allowed |= amounts_in(exc.get("suggested_action", ""))
        allowed.discard(0)
        return allowed

    # --- finding the thing asked about ----------------------------------

    def exceptions_for_cert(self, cert_id: str) -> list[dict]:
        return [e for e in self.exceptions() if e.get("cert_id") == cert_id]

    def exceptions_for_rows(self, fact_ids: set[str]) -> list[dict]:
        return [
            e for e in self.exceptions() if fact_ids.intersection(set(e.get("rows", [])))
        ]

    def by_amount(self, paise: int) -> list[dict]:
        """Certificates whose target is exactly this much money."""
        return [c for c in self.certificates() if int(c["target_paise"]) == paise]

    def by_date(self, on: date) -> list[dict]:
        """Certificates whose target row happened on this day."""
        out = []
        for cert in self.certificates():
            fact = self.fact(cert["target_fact"])
            if fact is not None and fact.occurred_on == on:
                out.append(cert)
        return out

    def by_reference(self, token: str) -> list[dict]:
        """Certificates naming a row, by payment id, UTR or fact id."""
        needle = token.lower()
        out = []
        for cert in self.certificates():
            names = [cert["target_fact"]] + [t["fact_id"] for t in cert["terms"]]
            labels = [self.label(name).lower() for name in names]
            if needle in [n.lower() for n in names] or needle in labels:
                out.append(cert)
                continue
            if needle in cert["claim"].lower():
                out.append(cert)
        return out

    def unmatched_exceptions(self) -> list[dict]:
        return [e for e in self.exceptions() if e["status"] in ("UNEXPLAINED", "AMBIGUOUS")]
