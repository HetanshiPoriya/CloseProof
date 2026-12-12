"""The rate card: what the fee and GST *should* be on a given date.

Both the generator and (later) the fee check read this one file, so
"what the fee should have been" has a single definition. Rates change,
so every rule carries an `effective_from` date and nothing is
hard-coded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from .money import pct_of_paise

DEFAULT_RATE_CARD = Path(__file__).resolve().parents[1] / "config" / "rate_card.yaml"

WILDCARD = "*"


def _as_date(value: object) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


@dataclass(frozen=True)
class Rule:
    id: str
    method: str
    card_type: str          # "debit" | "credit" | "prepaid" | "*"
    international: bool | None  # None means "either"
    min_amount_paise: int
    max_amount_paise: int | None
    fee_pct: str
    gst_pct: str
    effective_from: date

    def matches(
        self,
        method: str,
        card_type: str | None,
        international: bool,
        amount_paise: int,
        on: date,
    ) -> bool:
        if self.effective_from > on:
            return False
        if self.method != method:
            return False
        if self.card_type != WILDCARD and self.card_type != (card_type or ""):
            return False
        if self.international is not None and self.international != international:
            return False
        if amount_paise < self.min_amount_paise:
            return False
        if self.max_amount_paise is not None and amount_paise > self.max_amount_paise:
            return False
        return True

    @property
    def specificity(self) -> int:
        """Higher wins. A wildcard is worth less than a stated value."""
        score = 0
        if self.card_type != WILDCARD:
            score += 2
        if self.international is not None:
            score += 1
        if self.max_amount_paise is not None:
            score += 1
        return score


@dataclass(frozen=True)
class Exemption:
    id: str
    description: str
    method: str
    international: bool | None
    max_amount_paise: int
    effective_from: date

    def applies(
        self, method: str, international: bool, amount_paise: int, on: date
    ) -> bool:
        return (
            self.effective_from <= on
            and self.method == method
            and (self.international is None or self.international == international)
            and amount_paise <= self.max_amount_paise
        )


@dataclass(frozen=True)
class Quote:
    """What the rate card says, for one payment, on one date."""

    fee_paise: int
    tax_paise: int
    rule_id: str
    fee_pct: str
    gst_pct: str
    gst_exempt_by: str | None

    @property
    def total_paise(self) -> int:
        return self.fee_paise + self.tax_paise


class RateCardError(ValueError):
    pass


class RateCard:
    def __init__(
        self, rules: list[Rule], exemptions: list[Exemption], version: int = 1
    ) -> None:
        if not rules:
            raise RateCardError("rate card has no rules")
        self.rules = list(rules)
        self.exemptions = list(exemptions)
        self.version = version
        self.source_text: str = ""

    @classmethod
    def load(cls, path: str | Path = DEFAULT_RATE_CARD) -> "RateCard":
        text = Path(path).read_text(encoding="utf-8")
        raw = yaml.safe_load(text)
        rounding = raw.get("rounding", "half_up")
        if rounding != "half_up":
            raise RateCardError(f"only half_up rounding is supported, got {rounding!r}")
        rules = []
        for r in raw["rules"]:
            band = r.get("band") or {}
            rules.append(
                Rule(
                    id=r["id"],
                    method=r["method"],
                    card_type=str(r.get("card_type", WILDCARD)),
                    international=r.get("international"),
                    min_amount_paise=int(band.get("min_amount_paise", 0)),
                    max_amount_paise=(
                        None
                        if band.get("max_amount_paise") is None
                        else int(band["max_amount_paise"])
                    ),
                    fee_pct=str(r["fee_pct"]),
                    gst_pct=str(r["gst_pct"]),
                    effective_from=_as_date(r["effective_from"]),
                )
            )
        exemptions = [
            Exemption(
                id=e["id"],
                description=str(e.get("description", "")).strip(),
                method=e["method"],
                international=e.get("international"),
                max_amount_paise=int(e["max_amount_paise"]),
                effective_from=_as_date(e["effective_from"]),
            )
            for e in (raw.get("gst_exemptions") or [])
        ]
        card = cls(rules, exemptions, version=int(raw.get("version", 1)))
        card.source_text = text
        return card

    def rule_for(
        self,
        method: str,
        card_type: str | None,
        international: bool,
        amount_paise: int,
        on: date,
    ) -> Rule:
        hits = [
            r
            for r in self.rules
            if r.matches(method, card_type, international, amount_paise, on)
        ]
        if not hits:
            raise RateCardError(
                f"no rate card rule for method={method} card_type={card_type} "
                f"international={international} amount={amount_paise} on={on}"
            )
        newest = max(r.effective_from for r in hits)
        hits = [r for r in hits if r.effective_from == newest]
        best = max(r.specificity for r in hits)
        hits = [r for r in hits if r.specificity == best]
        if len(hits) > 1:
            raise RateCardError(
                "rate card is ambiguous: "
                + ", ".join(sorted(r.id for r in hits))
                + f" all match method={method} amount={amount_paise} on={on}"
            )
        return hits[0]

    def quote(
        self,
        method: str,
        amount_paise: int,
        on: date,
        card_type: str | None = None,
        international: bool = False,
    ) -> Quote:
        """The fee and GST this payment should have been charged."""
        rule = self.rule_for(method, card_type, international, amount_paise, on)
        fee = pct_of_paise(amount_paise, rule.fee_pct)
        exempt = next(
            (
                e
                for e in self.exemptions
                if e.applies(method, international, amount_paise, on)
            ),
            None,
        )
        tax = 0 if exempt else pct_of_paise(fee, rule.gst_pct)
        return Quote(
            fee_paise=fee,
            tax_paise=tax,
            rule_id=rule.id,
            fee_pct=rule.fee_pct,
            gst_pct=rule.gst_pct,
            gst_exempt_by=exempt.id if exempt else None,
        )
