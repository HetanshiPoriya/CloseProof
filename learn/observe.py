"""Step 1: look at past batches and write down what is there.

No answer key, no truth file: everything here is read from the batch's
own CSVs and from what the pipeline did with them. A credit "went with a
settlement" only if the verifier certified it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


TOKEN = re.compile(r"[A-Z][A-Z0-9&]{2,}")
NOT_ALNUM = re.compile(r"[^A-Z0-9]")

# Words that say nothing about who sent the money.
STOP_WORDS = frozenset(
    {
        "NEFT", "IMPS", "RTGS", "ACH", "UPI", "CR", "DR", "INT", "TRF",
        "PVT", "PRIV", "PRIVATE", "LIMITED", "LTD", "AND", "THE", "FOR",
    }
)


@dataclass
class CreditFact:
    """One bank credit, as the learner sees it."""

    fact_id: str
    batch: str
    narration: str
    ref_no: str
    paise: int
    matched_settlement: str | None
    utr_prefix_length: int = 0      # of the settlement it was matched to
    # For a credit nothing matched: the longest piece of any settlement's
    # UTR its text carries, and how many settlements share that piece. A
    # length with one owner is an opportunity; with two it is a trap.
    best_prefix_length: int = 0
    best_prefix_owners: int = 0

    @property
    def tokens(self) -> set[str]:
        return {
            token
            for token in TOKEN.findall(self.narration.upper())
            if token not in STOP_WORDS and not token.isdigit()
        }


@dataclass
class Evidence:
    """What several batches add up to."""

    batches: list[str] = field(default_factory=list)
    credits: list[CreditFact] = field(default_factory=list)

    @property
    def matched(self) -> list[CreditFact]:
        return [c for c in self.credits if c.matched_settlement]

    @property
    def unmatched(self) -> list[CreditFact]:
        return [c for c in self.credits if not c.matched_settlement]

    def token_counts(self) -> tuple[Counter, Counter]:
        """How often each word appears on a matched and an unmatched credit."""
        inside: Counter = Counter()
        outside: Counter = Counter()
        for credit in self.credits:
            target = inside if credit.matched_settlement else outside
            for token in credit.tokens:
                target[token] += 1
        return inside, outside

    def prefix_opportunities(self) -> list[CreditFact]:
        """Unmatched credits whose text carries a piece of exactly one UTR."""
        return [
            credit
            for credit in self.unmatched
            if credit.best_prefix_owners == 1 and credit.best_prefix_length >= 4
        ]

    def prefix_lengths(self) -> Counter:
        """For matched credits: how much of the UTR the text actually showed."""
        return Counter(
            credit.utr_prefix_length
            for credit in self.matched
            if credit.utr_prefix_length
        )

    def to_json(self) -> dict:
        inside, outside = self.token_counts()
        return {
            "batches": list(self.batches),
            "credits": len(self.credits),
            "matched": len(self.matched),
            "unmatched": len(self.unmatched),
            "words_on_matched_credits": dict(inside.most_common(15)),
            "words_only_on_unmatched_credits": {
                word: count
                for word, count in outside.most_common()
                if word not in inside
            },
            "utr_prefix_lengths_seen": dict(sorted(self.prefix_lengths().items())),
            "unmatched_credits_showing_one_utr": {
                credit.fact_id: credit.best_prefix_length
                for credit in self.prefix_opportunities()
            },
        }


def longest_prefix_shown(narration: str, ref_no: str, utr: str) -> int:
    """How many characters of this UTR the bank line actually carries.

    The text is read with its punctuation taken out, which is how a feed
    that splits a UTR in half still shows most of it.
    """
    if not utr:
        return 0
    if utr == ref_no:
        return len(utr)
    squashed = NOT_ALNUM.sub("", narration.upper())
    for length in range(len(utr), 3, -1):
        if utr[:length] in squashed:
            return length
    return 0


def _best_prefix(narration: str, ref_no: str, utrs) -> tuple[int, int]:
    """The longest piece of any UTR this text carries, and who owns it."""
    best = 0
    owners = 0
    for utr in utrs:
        length = longest_prefix_shown(narration, ref_no, utr)
        if length > best:
            best, owners = length, 1
        elif length and length == best:
            owners += 1
    return best, owners


def observe(batches: list[str | Path], out_root: str | Path = "out/learn") -> Evidence:
    """Reconcile each batch and write down what its credits did."""
    # Imported here, not at the top: `run` imports the learner to use
    # what it has learned, and the learner runs `run` to learn it.
    from run import reconcile

    evidence = Evidence()
    for batch_dir in batches:
        batch = Path(batch_dir)
        evidence.batches.append(batch.name)
        _report, store, _queue, _journal = reconcile(
            batch, out_dir=Path(out_root) / batch.name
        )
        facts = {f.fact_id: f for f in store.facts()}
        settlement_of_credit: dict[str, str] = {}
        for match in store.matches():
            if match["link"] != "settlement->bank_credit":
                continue
            left = match["left_fact"]
            if left.startswith("settlement:"):
                settlement_of_credit[match["right_fact"]] = left.split(":", 1)[1]

        utr_of_settlement: dict[str, str] = {}
        for fact in facts.values():
            if fact.source != "recon":
                continue
            settlement_id = fact.key("settlement_id")
            utr = fact.key("settlement_utr")
            if settlement_id and utr:
                utr_of_settlement.setdefault(str(settlement_id), str(utr))

        for fact in facts.values():
            if fact.kind != "bank_credit":
                continue
            settlement_id = settlement_of_credit.get(fact.fact_id)
            narration = str(fact.key("narration") or "")
            ref_no = str(fact.key("ref_no") or "")
            credit = CreditFact(
                fact_id=fact.fact_id,
                batch=batch.name,
                narration=narration,
                ref_no=ref_no,
                paise=fact.amount_paise,
                matched_settlement=settlement_id,
                utr_prefix_length=longest_prefix_shown(
                    narration, ref_no, utr_of_settlement.get(settlement_id or "", "")
                ),
            )
            if settlement_id is None:
                length, owners = _best_prefix(
                    narration, ref_no, utr_of_settlement.values()
                )
                credit.best_prefix_length = length
                credit.best_prefix_owners = owners
            evidence.credits.append(credit)
        store.close()
    return evidence
