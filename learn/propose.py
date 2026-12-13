"""Step 2: turn observations into rules, as data.

Two kinds of candidate, and neither of them is clever:

  - a **match rule**, in exactly the YAML shape `config/rules.yaml`
    uses, so Tier 2 runs it with no new code at all;
  - an **outside pattern**: words that have only ever appeared on credits
    no settlement could account for. It never matches anything - it
    labels a credit as not being a Razorpay settlement, which is the
    difference between an unknown and an answer.

Both carry their evidence, and both get a readable id.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .observe import Evidence

# A word must appear on this many credits before it is worth a rule, so a
# single odd narration cannot become a pattern.
MIN_SIGHTINGS = 3
# ... and on none of the credits that did go with a settlement.
MAX_SIGHTINGS_INSIDE = 0
MIN_PREFIX_LENGTH = 8


@dataclass
class Candidate:
    rule_id: str
    kind: str                       # match_rule | outside_pattern
    body: dict
    evidence: dict = field(default_factory=dict)
    description: str = ""

    def to_json(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "kind": self.kind,
            "body": dict(self.body),
            "evidence": dict(self.evidence),
            "description": self.description,
        }


def propose(evidence: Evidence) -> list[Candidate]:
    """Every candidate this evidence supports, in a fixed order."""
    out: list[Candidate] = []
    out.extend(_outside_patterns(evidence))
    out.extend(_prefix_rules(evidence))
    return out


def _dedupe_by_coverage(
    candidates: list[Candidate], evidence: Evidence
) -> list[Candidate]:
    """Two words on the same lines are one pattern, not two.

    "SAVINGS" and "INTEREST" arrive together on every interest credit, so
    keeping both would double the ledger without learning anything twice.
    """
    import re as _re

    kept: list[Candidate] = []
    covered: list[frozenset[str]] = []
    for candidate in candidates:
        pattern = _re.compile(candidate.body["pattern"])
        hits = frozenset(
            credit.fact_id
            for credit in evidence.unmatched
            if pattern.search(credit.narration.upper())
        )
        if hits in covered:
            continue
        covered.append(hits)
        kept.append(candidate)
    return kept


def _outside_patterns(evidence: Evidence) -> list[Candidate]:
    """Words that only ever turn up on credits nothing could account for.

    "ACME DISTRIBUTORS", "SAVINGS INTEREST": a shop's other income. The
    pattern does not prove where the money came from. What it adds to a
    credit no settlement explains is that this has happened before, the
    same way, which is the difference between "unknown" and "not ours".
    """
    inside, outside = evidence.token_counts()
    words = sorted(
        word
        for word, count in outside.items()
        if count >= MIN_SIGHTINGS and inside.get(word, 0) <= MAX_SIGHTINGS_INSIDE
    )
    if not words:
        return []

    seen_on = {
        word: sorted(
            {c.batch for c in evidence.unmatched if word in c.tokens}
        )
        for word in words
    }
    return _dedupe_by_coverage(
        [
        Candidate(
            rule_id=f"L-OUT-{_slug(word)}",
            kind="outside_pattern",
            body={
                "pattern": rf"\b{re.escape(word)}\b",
                "word": word,
                "link": "settlement->bank_credit",
            },
            evidence={
                "seen_on_unmatched_credits": outside[word],
                "seen_on_matched_credits": inside.get(word, 0),
                "batches": seen_on[word],
            },
            description=(
                f'"{word}" has appeared on {outside[word]} credits that no '
                "settlement could account for, and on none that any settlement "
                "could"
            ),
        )
        for word in words
        ],
        evidence,
    )


def _prefix_rules(evidence: Evidence) -> list[Candidate]:
    """The bank cuts its descriptions, so a UTR often shows only in part.

    If every certified credit whose text carried a partial UTR carried at
    least k characters of it, then k is what this feed can be trusted to
    show - and a credit carrying a unique k-character prefix is worth
    proposing as that settlement. The arithmetic still has to be exact
    and the candidate still has to be unique both ways, so the rule can
    only ever close a case the amount already agrees with.
    """
    chances = [
        credit
        for credit in evidence.prefix_opportunities()
        if credit.best_prefix_length >= MIN_PREFIX_LENGTH
    ]
    if not chances:
        return []          # nothing a prefix rule would close: do not propose it

    lengths = evidence.prefix_lengths()
    trusted = [
        length for length in lengths if length >= MIN_PREFIX_LENGTH
    ]
    if not trusted:
        return []
    # Short enough to close the cases that are waiting, never shorter than
    # the shortest piece a certified credit has actually shown.
    shortest = max(
        min(trusted), min(credit.best_prefix_length for credit in chances)
    )
    return [
        Candidate(
            rule_id=f"L-BANK-PREFIX-{shortest}",
            kind="match_rule",
            body={
                "id": f"L-BANK-PREFIX-{shortest}",
                "link": "settlement->bank_credit",
                "when": {
                    "amount_equal": True,
                    "date_window_working_days": [0, 5],
                    "utr_prefix_min_length": shortest,
                },
                "require_unique_candidate": True,
                "description": (
                    "The bank text carries at least the first "
                    f"{shortest} characters of the settlement's UTR, the "
                    "amount agrees to the paisa, and nothing else fits."
                ),
            },
            evidence={
                "prefix_lengths_seen": dict(sorted(lengths.items())),
                "shortest_trusted": shortest,
                "credits_it_could_close": [c.fact_id for c in chances],
            },
            description=(
                f"certified credits in these batches showed at least {shortest} "
                "characters of their UTR, so a unique prefix of that length is "
                "worth proposing"
            ),
        )
    ]


def _slug(word: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "-", word.upper()).strip("-")
