"""The learning ledger: what was proposed, what it scored, what happened.

A learned rule is only trustworthy if its history is readable, so the
ledger is a plain JSON file in the repo. It records every candidate the
learner has ever proposed, the evidence behind it, every backtest it has
been through, and how many clean shadow runs it has to its name.

Nothing here decides anything. It remembers.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

DEFAULT_PATH = Path("learn/ledger.json")

# How many clean backtests in a row a rule needs before it is allowed to
# publish a match. Three is the design document's shadow mode: long
# enough that one lucky batch cannot promote a rule.
SHADOW_BATCHES = 3


@dataclass
class LedgerEntry:
    rule_id: str
    kind: str                       # match_rule | outside_pattern
    body: dict
    evidence: dict
    first_seen: str
    shadow_runs: list[dict] = field(default_factory=list)
    enabled: bool = False
    enabled_on: str | None = None
    retired: bool = False
    retired_because: str = ""

    @property
    def clean_runs(self) -> int:
        """Consecutive backtests with nothing wrong in them."""
        count = 0
        for run in reversed(self.shadow_runs):
            if not run.get("clean"):
                break
            count += 1
        return count

    @property
    def closed(self) -> int:
        return sum(int(run.get("closed", 0)) for run in self.shadow_runs)

    @property
    def ready(self) -> bool:
        """Three clean runs, and something to show for them."""
        return (
            not self.retired
            and not self.enabled
            and self.clean_runs >= SHADOW_BATCHES
            and self.closed > 0
        )

    @property
    def idle(self) -> bool:
        """Clean, and useless: it has never closed a case.

        A rule like this is not dangerous, it is clutter, and clutter in a
        rule set is its own kind of risk - nobody reads a file of rules
        that do nothing.
        """
        return (
            not self.retired
            and not self.enabled
            and self.clean_runs >= SHADOW_BATCHES
            and self.closed == 0
        )

    def to_json(self) -> dict:
        data = asdict(self)
        data["clean_runs"] = self.clean_runs
        data["closed"] = self.closed
        return data


@dataclass
class Ledger:
    path: Path = DEFAULT_PATH
    entries: dict[str, LedgerEntry] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path = DEFAULT_PATH) -> "Ledger":
        path = Path(path)
        ledger = cls(path=path)
        if not path.exists():
            return ledger
        raw = json.loads(path.read_text(encoding="utf-8"))
        for item in raw.get("rules", []):
            entry = LedgerEntry(
                rule_id=item["rule_id"],
                kind=item["kind"],
                body=item["body"],
                evidence=item.get("evidence", {}),
                first_seen=item.get("first_seen", ""),
                shadow_runs=item.get("shadow_runs", []),
                enabled=bool(item.get("enabled")),
                enabled_on=item.get("enabled_on"),
                retired=bool(item.get("retired")),
                retired_because=item.get("retired_because", ""),
            )
            ledger.entries[entry.rule_id] = entry
        return ledger

    def save(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "shadow_batches_required": SHADOW_BATCHES,
                    "rules": [
                        self.entries[key].to_json() for key in sorted(self.entries)
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return self.path

    # ------------------------------------------------------------- writing

    def see(self, candidate) -> LedgerEntry:
        """Record a candidate, or return the one already known."""
        entry = self.entries.get(candidate.rule_id)
        if entry is None:
            entry = LedgerEntry(
                rule_id=candidate.rule_id,
                kind=candidate.kind,
                body=candidate.body,
                evidence=candidate.evidence,
                first_seen=date.today().isoformat(),
            )
            self.entries[entry.rule_id] = entry
        else:
            entry.evidence = candidate.evidence
        return entry

    def record(self, rule_id: str, result: dict) -> LedgerEntry:
        entry = self.entries[rule_id]
        entry.shadow_runs.append(result)
        if not result.get("clean") and entry.enabled:
            entry.retired = True
            entry.retired_because = str(result.get("why", "a backtest failed"))
            entry.enabled = False
        return entry

    def retire(self, rule_id: str, because: str) -> LedgerEntry:
        entry = self.entries[rule_id]
        entry.retired = True
        entry.retired_because = because
        entry.enabled = False
        return entry

    def promote(self, rule_id: str) -> LedgerEntry:
        entry = self.entries[rule_id]
        entry.enabled = True
        entry.enabled_on = date.today().isoformat()
        return entry

    # ------------------------------------------------------------- reading

    @property
    def enabled(self) -> list[LedgerEntry]:
        return [e for e in self.entries.values() if e.enabled and not e.retired]

    @property
    def shadowed(self) -> list[LedgerEntry]:
        return [e for e in self.entries.values() if not e.enabled and not e.retired]
