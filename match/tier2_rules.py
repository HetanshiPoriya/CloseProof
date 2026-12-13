"""Tier 2: rules, written as data.

Each rule says which link it closes and what must be true. The safety
line is `require_unique_candidate`, and CloseProof reads it strictly: a
rule fires only when the case has exactly one candidate *and* that
candidate has exactly one case. If two settlements of the same amount
could take the same credit, neither gets it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from common.bankcal import BankCalendar

from .certificate import LINK_SETTLEMENT_BANK, CertIds, Leftover, Proposal
from .index import FactIndex, SettlementGroup, terms_for
from .tier1_keys import TierOutput

TIER = "tier2"
NOT_ALNUM = re.compile(r"[^A-Z0-9]")
DEFAULT_RULES = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"


class RuleError(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    id: str
    link: str
    when: dict[str, Any]
    require_unique_candidate: bool
    description: str = ""

    KNOWN_CONDITIONS = frozenset(
        {
            "amount_equal",
            "date_window_working_days",
            "narration_matches",
            # phase 6: how much of the UTR the bank text has to carry.
            # A learned rule uses this; the hand-written ones do not.
            "utr_prefix_min_length",
        }
    )

    def __post_init__(self) -> None:
        unknown = set(self.when) - self.KNOWN_CONDITIONS
        if unknown:
            raise RuleError(
                f"rule {self.id} uses conditions CloseProof does not know: "
                + ", ".join(sorted(unknown))
            )
        if not self.require_unique_candidate:
            raise RuleError(
                f"rule {self.id} has require_unique_candidate off; a rule that "
                "may guess is not allowed"
            )

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "link": self.link,
            "when": dict(self.when),
            "require_unique_candidate": self.require_unique_candidate,
            "description": self.description.strip(),
        }


def load_rules(path: str | Path = DEFAULT_RULES) -> list[Rule]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    rules = [
        Rule(
            id=item["id"],
            link=item["link"],
            when=dict(item.get("when") or {}),
            require_unique_candidate=bool(item.get("require_unique_candidate", False)),
            description=str(item.get("description", "")),
        )
        for item in (raw.get("rules") or [])
    ]
    ids = [r.id for r in rules]
    if len(set(ids)) != len(ids):
        raise RuleError("two rules share an id")
    return rules


def _fits(
    rule: Rule,
    group: SettlementGroup,
    credit,
    expected_paise: int,
    cal: BankCalendar,
) -> bool:
    when = rule.when
    if when.get("amount_equal") and expected_paise != credit.amount_paise:
        return False
    window = when.get("date_window_working_days")
    if window is not None:
        settled_at: date | None = group.settled_at
        credited_on = credit.occurred_on
        if settled_at is None or credited_on is None:
            return False
        days = cal.working_days_between(settled_at, credited_on)
        if not window[0] <= days <= window[1]:
            return False
    pattern = when.get("narration_matches")
    if pattern is not None:
        text = str(credit.key("narration") or "").upper()
        if not re.search(pattern, text):
            return False
    least = when.get("utr_prefix_min_length")
    if least is not None:
        if not _shows_utr_prefix(credit, group, int(least)):
            return False
    return True


def _shows_utr_prefix(credit, group: SettlementGroup, least: int) -> bool:
    """Does this bank line carry at least `least` characters of one of this
    settlement's UTRs?

    The text is read with its punctuation taken out, the same way Tier 1
    reads it, so a feed that split a UTR in half still counts. A prefix
    is weaker evidence than a whole UTR, which is why a rule that uses it
    also has to agree on the amount and be unique both ways - and why
    `least` is learned from the feed rather than guessed.
    """
    squashed = NOT_ALNUM.sub("", str(credit.key("narration") or "").upper())
    ref = str(credit.key("ref_no") or "")
    for utr in group.utrs:
        if len(utr) < least:
            continue
        prefix = utr[:least]
        if prefix in squashed or (ref and ref.startswith(prefix)):
            return True
    return False


def run(
    index: FactIndex,
    ids: CertIds,
    done: TierOutput,
    rules: list[Rule] | None = None,
    cal: BankCalendar | None = None,
) -> TierOutput:
    """Apply the rules to whatever Tier 1 left open."""
    rules = rules if rules is not None else load_rules()
    cal = cal or BankCalendar.load()
    out = TierOutput()

    open_settlements = [
        group
        for group in index.settlement_list
        if group.settlement_id not in done.matched_settlements
        and group.paying_rows
    ]
    open_credits = [
        credit
        for credit in index.bank_credits
        if credit.fact_id not in done.matched_bank_credits
    ]
    expected = {g.settlement_id: g.expected_credit_paise() for g in open_settlements}

    for rule in rules:
        if rule.link != LINK_SETTLEMENT_BANK:
            continue
        taken_settlements = out.matched_settlements
        taken_credits = out.matched_bank_credits

        pairs: dict[str, list] = {}
        for group in open_settlements:
            if group.settlement_id in taken_settlements:
                continue
            pairs[group.settlement_id] = [
                credit
                for credit in open_credits
                if credit.fact_id not in taken_credits
                and _fits(rule, group, credit, expected[group.settlement_id], cal)
            ]

        # How many settlements each credit could belong to, under this rule.
        claims: dict[str, int] = {}
        for candidates in pairs.values():
            for credit in candidates:
                claims[credit.fact_id] = claims.get(credit.fact_id, 0) + 1

        for settlement_id in sorted(pairs):
            candidates = pairs[settlement_id]
            group = index.settlements[settlement_id]
            if not candidates:
                continue
            if len(candidates) > 1:
                out.leftovers.append(
                    Leftover(
                        kind="rule_found_several_candidates",
                        link=LINK_SETTLEMENT_BANK,
                        rows=[group.subject],
                        gap_paise=expected[settlement_id],
                        status="AMBIGUOUS",
                        reason_code="AMBIGUOUS",
                        note=(
                            f"{rule.id} found {len(candidates)} bank credits that "
                            f"could be {settlement_id}; it will not guess"
                        ),
                        candidates=[c.fact_id for c in candidates],
                    )
                )
                continue
            credit = candidates[0]
            if claims.get(credit.fact_id, 0) > 1:
                out.leftovers.append(
                    Leftover(
                        kind="rule_candidate_wanted_twice",
                        link=LINK_SETTLEMENT_BANK,
                        rows=[group.subject, credit.fact_id],
                        gap_paise=expected[settlement_id],
                        status="AMBIGUOUS",
                        reason_code="AMBIGUOUS",
                        note=(
                            f"{rule.id} matched {settlement_id} to "
                            f"{credit.key('line_id')}, but "
                            f"{claims[credit.fact_id]} settlements fit that same "
                            "credit; it will not guess"
                        ),
                        candidates=[credit.fact_id],
                    )
                )
                continue
            if credit.fact_id in taken_credits:
                continue

            terms = []
            for row in group.paying_rows:
                terms.extend(terms_for(row))
            out.proposals.append(
                Proposal(
                    cert_id=ids.next(),
                    claim=(
                        f"bank credit {credit.key('line_id')} is settlement "
                        f"{settlement_id}"
                    ),
                    link=LINK_SETTLEMENT_BANK,
                    target_fact=credit.fact_id,
                    terms=terms,
                    proposed_by=f"tier2_rules:{rule.id}",
                    tier=TIER,
                    left_fact=group.subject,
                    right_fact=credit.fact_id,
                    date_window_days=int(
                        (rule.when.get("date_window_working_days") or [0, 0])[1]
                    ),
                    detail=f"rule {rule.id}",
                )
            )
            out.matched_settlements.add(settlement_id)
            out.matched_bank_credits.add(credit.fact_id)

    return out
