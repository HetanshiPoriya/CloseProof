"""The verifier gate.

Small, separate, no AI. It trusts nothing it is given except fact ids: it
looks up every amount itself, re-reads the source rows to check they have
not changed, and does all its arithmetic in integer paise.

A certificate is accepted only if every check passes:

  1. facts exist and are unchanged
  2. the signed sum of the terms equals the target, to 0 paise
  3. no row is already part of another accepted certificate for that link
  4. every term falls inside the allowed window around the target's date
  5. every reason cited passes its own check
  6. every fee used is compared with the rate card in force on that date

Check 6 does not reject a match whose arithmetic is exact: the money
provably arrived. It records what the fee should have been, and the run
raises a fee exception for the difference.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from common.rate_card import RateCard
from store.db import Fact, FactStore, row_hash

from .reasons import CHECKS

# How far a term's own date may sit from the target's date, per link.
# A rule may ask for a wider window; it can never ask for a narrower one.
WINDOW_DAYS = {
    "order->payment": 2,
    # the detective's own link: an order behind a held payment can be
    # three weeks older than the credit that finally pays it
    "ledger->bank_credit": 21,
    "payment->settlement_line": 21,   # a held payment is released days later
    "settlement->bank_credit": 7,
}
DEFAULT_WINDOW_DAYS = 7

ALLOWED_FIELDS = {"amount", "fee", "tax", "debit", "credit", "net"}

# A rounding difference has no row to point at, so it is the one thing a
# certificate may claim without a term for it: at most one paisa, and
# only when ROUNDING is cited as a reason.
RESIDUAL_CODE = "ROUNDING"
MAX_RESIDUAL_PAISE = 1


@dataclass
class FeeFinding:
    """Check 6: the fee charged is not the fee the rate card asks for."""

    fact_id: str
    rule_id: str
    charged_fee_paise: int
    charged_tax_paise: int
    expected_fee_paise: int
    expected_tax_paise: int
    gst_exempt_by: str | None

    @property
    def difference_paise(self) -> int:
        return (self.charged_fee_paise + self.charged_tax_paise) - (
            self.expected_fee_paise + self.expected_tax_paise
        )

    @property
    def reason_code(self) -> str:
        if self.gst_exempt_by and self.charged_tax_paise != self.expected_tax_paise:
            return "GST_ON_EXEMPT_CARD"
        return "FEE_RATE_MISMATCH"

    def to_json(self) -> dict:
        return {
            "fact_id": self.fact_id,
            "rule_id": self.rule_id,
            "reason_code": self.reason_code,
            "charged_paise": self.charged_fee_paise + self.charged_tax_paise,
            "expected_paise": self.expected_fee_paise + self.expected_tax_paise,
            "difference_paise": self.difference_paise,
            "gst_exempt_by": self.gst_exempt_by,
        }


@dataclass
class Verdict:
    cert_id: str
    accepted: bool
    failed_check: str | None = None
    detail: str = ""
    sum_paise: int = 0
    target_paise: int = 0
    fee_findings: list[FeeFinding] = field(default_factory=list)


class Verifier:
    def __init__(
        self,
        store: FactStore,
        batch_dir: str | Path,
        rate_card: RateCard | None = None,
    ) -> None:
        self.store = store
        self.batch_dir = Path(batch_dir)
        self.rate_card = rate_card or RateCard.load()
        self._facts: dict[str, Fact] = {f.fact_id: f for f in store.facts()}
        self._source_hashes = self._read_sources()
        self._used: dict[str, dict[str, str]] = {}   # link -> fact_id -> cert_id

    # ------------------------------------------------------------- check 1

    def _read_sources(self) -> dict[tuple[str, int], str]:
        """Re-read the input files and hash each row, independently of the
        code that loaded them."""
        hashes: dict[tuple[str, int], str] = {}
        for path in sorted(self.batch_dir.glob("*.csv")):
            with path.open(encoding="utf-8", newline="") as handle:
                for row_no, raw in enumerate(csv.DictReader(handle), start=1):
                    hashes[(path.name, row_no)] = row_hash(raw)
        return hashes

    # ----------------------------------------------------------------- api

    def reset(self) -> None:
        """Forget which rows have been used. For tests that verify one
        certificate at a time; a run never calls it."""
        self._used.clear()

    def check_reason(self, reason: dict) -> str | None:
        """Check one reason on its own, with no certificate around it.

        A finding - a late date, an unreadable description - moves no
        money, so there is no sum to prove and nothing to match against.
        It still has to be true, and this is the same check 5 the
        certificates go through.
        """
        code = str(reason.get("code", ""))
        check = CHECKS.get(code)
        if check is None:
            return f"the verifier cannot check the reason {code}"
        return check(reason, self._facts, self.rate_card)

    def verify(self, proposal) -> Verdict:
        """Accept or reject one proposed certificate."""
        cert = proposal.to_json() if hasattr(proposal, "to_json") else dict(proposal)
        cert_id = str(cert.get("cert_id", "CERT-?"))
        link = str(cert.get("link", ""))
        terms = list(cert.get("terms") or [])
        target_id = str((cert.get("target") or {}).get("fact_id", ""))

        if not terms:
            return Verdict(cert_id, False, "2_sum_is_exact", "a certificate with no terms proves nothing")

        # 1. facts exist and are unchanged
        needed = [target_id] + [str(t.get("fact_id")) for t in terms]
        for fact_id in needed:
            fact = self._facts.get(fact_id)
            if fact is None:
                return Verdict(cert_id, False, "1_facts_exist", f"{fact_id} is not in the fact store")
            source = self._source_hashes.get((fact.file, fact.row_no))
            if source is None:
                return Verdict(
                    cert_id, False, "1_facts_exist",
                    f"{fact_id} came from {fact.file} row {fact.row_no}, which is gone",
                )
            if source != fact.row_hash:
                return Verdict(
                    cert_id, False, "1_facts_unchanged",
                    f"{fact_id} no longer matches {fact.file} row {fact.row_no}",
                )

        target = self._facts[target_id]
        target_paise = target.field("amount")
        if target_paise is None:
            return Verdict(cert_id, False, "2_sum_is_exact", f"{target_id} has no amount to prove")

        # 2. the sum is exact, in integer paise
        total = 0
        for term in terms:
            fact = self._facts[str(term["fact_id"])]
            name = str(term.get("field"))
            sign = int(term.get("sign", 0))
            if name not in ALLOWED_FIELDS:
                return Verdict(cert_id, False, "2_sum_is_exact", f"no such field: {name}")
            if sign not in (1, -1):
                return Verdict(cert_id, False, "2_sum_is_exact", f"a term's sign must be 1 or -1, got {sign}")
            value = fact.field(name)
            if value is None:
                return Verdict(cert_id, False, "2_sum_is_exact", f"{fact.fact_id} has no field {name}")
            total += sign * value
        residual = int(cert.get("residual_paise") or 0)
        if residual:
            codes = {str(r.get("code", "")) for r in cert.get("reasons") or []}
            if RESIDUAL_CODE not in codes:
                return Verdict(
                    cert_id, False, "2_sum_is_exact",
                    f"a residual of {residual} paise is claimed without citing "
                    f"{RESIDUAL_CODE}",
                    sum_paise=total, target_paise=target_paise,
                )
            if abs(residual) > MAX_RESIDUAL_PAISE:
                return Verdict(
                    cert_id, False, "2_sum_is_exact",
                    f"a residual of {residual} paise is larger than a rounding "
                    f"difference of {MAX_RESIDUAL_PAISE} paisa",
                    sum_paise=total, target_paise=target_paise,
                )
        if total + residual != target_paise:
            return Verdict(
                cert_id, False, "2_sum_is_exact",
                f"the terms add up to {total} paise but {target_id} is "
                f"{target_paise}"
                + (f", even allowing a residual of {residual}" if residual else ""),
                sum_paise=total, target_paise=target_paise,
            )

        # 3. no double use, within this link
        used = self._used.setdefault(link, {})
        for fact_id in needed:
            if fact_id in used:
                return Verdict(
                    cert_id, False, "3_no_double_use",
                    f"{fact_id} is already proved by {used[fact_id]} for {link}",
                    sum_paise=total, target_paise=target_paise,
                )

        # 4. dates make sense
        window = max(
            int(cert.get("date_window_days") or 0),
            WINDOW_DAYS.get(link, DEFAULT_WINDOW_DAYS),
        )
        target_day = target.occurred_on
        if target_day is not None:
            for term in terms:
                fact = self._facts[str(term["fact_id"])]
                day = fact.occurred_on
                if day is None:
                    continue
                if abs((day - target_day).days) > window:
                    return Verdict(
                        cert_id, False, "4_dates_make_sense",
                        f"{fact.fact_id} is dated {day} but {target_id} is dated "
                        f"{target_day}, more than {window} days apart",
                        sum_paise=total, target_paise=target_paise,
                    )

        # 5. reasons are true
        for reason in cert.get("reasons") or []:
            code = str(reason.get("code", ""))
            check = CHECKS.get(code)
            if check is None:
                return Verdict(
                    cert_id, False, "5_reasons_are_true",
                    f"the verifier cannot check the reason {code}, so it will not accept it",
                    sum_paise=total, target_paise=target_paise,
                )
            problem = check(reason, self._facts, self.rate_card)
            if problem:
                return Verdict(
                    cert_id, False, "5_reasons_are_true",
                    f"{code}: {problem}",
                    sum_paise=total, target_paise=target_paise,
                )

        # 6. fees follow the rate card
        findings = self._check_fees(terms)

        for fact_id in needed:
            used[fact_id] = cert_id
        return Verdict(
            cert_id, True, None, "", sum_paise=total, target_paise=target_paise,
            fee_findings=findings,
        )

    # ------------------------------------------------------------- check 6

    def _check_fees(self, terms: list[dict]) -> list[FeeFinding]:
        findings: list[FeeFinding] = []
        seen: set[str] = set()
        for term in terms:
            if str(term.get("field")) not in ("fee", "tax"):
                continue
            fact = self._facts[str(term["fact_id"])]
            if fact.kind != "recon_payment" or fact.fact_id in seen:
                continue
            seen.add(fact.fact_id)
            payment = self._facts.get(f"payment:{fact.key('payment_id')}")
            if payment is None:
                continue
            # The fee is set when the payment is captured, not when it is
            # settled. A rate that changed in between must not be applied
            # backwards.
            on: date | None = payment.occurred_on or fact.occurred_on
            if on is None:
                continue
            quote = self.rate_card.quote(
                method=str(payment.key("method")),
                amount_paise=fact.field("amount"),
                on=on,
                card_type=payment.key("card_type"),
                international=bool(payment.key("international")),
            )
            if (fact.field("fee"), fact.field("tax")) == (
                quote.fee_paise,
                quote.tax_paise,
            ):
                continue
            findings.append(
                FeeFinding(
                    fact_id=fact.fact_id,
                    rule_id=quote.rule_id,
                    charged_fee_paise=fact.field("fee"),
                    charged_tax_paise=fact.field("tax"),
                    expected_fee_paise=quote.fee_paise,
                    expected_tax_paise=quote.tax_paise,
                    gst_exempt_by=quote.gst_exempt_by,
                )
            )
        return findings
