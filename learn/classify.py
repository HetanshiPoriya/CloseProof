"""Using what was learned, on a live batch.

An outside pattern does one thing: it turns "no settlement explains this
credit" into "no settlement explains this credit, and money arriving with
this description has never been a settlement in any batch we have seen".

That second half is history, not arithmetic, so it is never allowed to
stand on its own. The verifier checks the half that is checkable - that
nothing in this batch can account for the credit, and that the pattern
really does match its description - and the exception carries the
history so a person can judge it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .ledger import DEFAULT_PATH, Ledger

CODE = "OUTSIDE_RAZORPAY"


@dataclass(frozen=True)
class OutsidePattern:
    rule_id: str
    word: str
    pattern: str
    seen_on: int
    batches: tuple[str, ...]

    @property
    def regex(self) -> re.Pattern:
        return re.compile(self.pattern)

    def matches(self, narration: str) -> bool:
        return bool(self.regex.search((narration or "").upper()))

    def why(self, line_id: str) -> str:
        where = ", ".join(self.batches[:3])
        return (
            f"no settlement in this batch can account for {line_id}, and "
            f'"{self.word}" has appeared on {self.seen_on} such credits in '
            f"earlier batches ({where}) and never on one that did belong to a "
            f"settlement, so {self.rule_id} labels it as income from outside "
            "Razorpay"
        )


def outside_patterns(path: str | Path = DEFAULT_PATH) -> list[OutsidePattern]:
    """The promoted patterns, in a fixed order."""
    ledger = Ledger.load(path)
    out = [
        OutsidePattern(
            rule_id=entry.rule_id,
            word=str(entry.body.get("word", "")),
            pattern=str(entry.body.get("pattern", "")),
            seen_on=int(entry.evidence.get("seen_on_unmatched_credits", 0)),
            batches=tuple(entry.evidence.get("batches", [])),
        )
        for entry in ledger.enabled
        if entry.kind == "outside_pattern" and entry.body.get("pattern")
    ]
    return sorted(out, key=lambda p: p.rule_id)


def label(narration: str, patterns: list[OutsidePattern]) -> OutsidePattern | None:
    for pattern in patterns:
        if pattern.matches(narration):
            return pattern
    return None
