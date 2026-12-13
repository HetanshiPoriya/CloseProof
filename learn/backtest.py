"""Step 3: try a candidate on past batches, and let the verifier judge.

The one rule of this module: **the answer key is never opened.** A
candidate match rule is good if every certificate it causes is accepted
by the verifier, it introduces no ambiguity, it closes at least one case
that was open before, and the trap set still refuses every decoy. A
candidate outside pattern is good if, in every batch, it would only ever
have labelled credits that no settlement could account for.

That is a weaker test than scoring against the truth, and it is the only
one a real deployment has. It is also enough: a wrong match cannot pass
it, because a wrong match cannot pass the verifier.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from match.tier2_rules import Rule, load_rules

from .observe import Evidence
from .propose import Candidate


@dataclass
class Backtest:
    rule_id: str
    batch: str
    clean: bool = True
    closed: int = 0
    refused: int = 0
    ambiguous: int = 0
    why: str = ""
    detail: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "batch": self.batch,
            "clean": self.clean,
            "closed": self.closed,
            "refused": self.refused,
            "ambiguous": self.ambiguous,
            "why": self.why,
            "detail": self.detail[:10],
        }


def _rule_of(candidate: Candidate) -> Rule:
    body = candidate.body
    return Rule(
        id=body["id"],
        link=body["link"],
        when=dict(body["when"]),
        require_unique_candidate=bool(body.get("require_unique_candidate")),
        description=str(body.get("description", "")),
    )


def backtest_match_rule(
    candidate: Candidate,
    batch_dir: str | Path,
    out_root: str | Path = "out/learn",
    rules_path: str | Path | None = None,
) -> Backtest:
    """Run the batch with and without the candidate, and compare."""
    batch = Path(batch_dir)
    result = Backtest(rule_id=candidate.rule_id, batch=batch.name)
    rule = _rule_of(candidate)

    base_rules = load_rules(rules_path) if rules_path else load_rules()
    before = _run(batch, base_rules, Path(out_root) / f"{batch.name}_before")
    after = _run(batch, base_rules + [rule], Path(out_root) / f"{batch.name}_after")

    mine = [
        c
        for c in after["certificates"]
        if c.get("proposed_by") == f"tier2_rules:{rule.id}"
    ]
    refused = [c for c in mine if c["verdict"] != "ACCEPTED"]
    result.closed = len(before["unmatched_credits"] - after["unmatched_credits"])
    result.refused = len(refused)
    result.ambiguous = max(0, after["ambiguous"] - before["ambiguous"])

    if refused:
        result.clean = False
        result.why = (
            f"the verifier refused {len(refused)} certificate(s) this rule proposed"
        )
        result.detail = [f"{c['cert_id']}: {c['failed_check']}" for c in refused]
    elif result.ambiguous:
        result.clean = False
        result.why = f"the rule introduced {result.ambiguous} new ambiguous case(s)"
    elif after["unmatched_credits"] - before["unmatched_credits"]:
        result.clean = False
        result.why = "a credit that was matched before is not matched now"
    return result


def _run(batch: Path, rules: list[Rule], out: Path) -> dict:
    """One reconciliation, with these rules, reduced to what matters here."""
    # Imported here, not at the top: `run` imports the learner to use
    # what it has learned, and the learner runs `run` to learn it.
    from run import reconcile

    report, store, queue, _journal = reconcile(batch, out_dir=out, rules=rules)
    certificates = store.certificates()
    matched = {
        match["right_fact"]
        for match in store.matches()
        if match["link"] == "settlement->bank_credit"
    }
    credits = {
        fact.fact_id for fact in store.facts() if fact.kind == "bank_credit"
    }
    out_dict = {
        "certificates": certificates,
        "unmatched_credits": credits - matched,
        "ambiguous": sum(
            1 for item in queue.items if item.status == "AMBIGUOUS"
        ),
    }
    store.close()
    return out_dict


def backtest_outside_pattern(
    candidate: Candidate, evidence: Evidence
) -> list[Backtest]:
    """Would this pattern ever have labelled a credit that did match?"""
    import re

    pattern = re.compile(candidate.body["pattern"])
    out: list[Backtest] = []
    for batch in evidence.batches:
        credits = [c for c in evidence.credits if c.batch == batch]
        hits = [c for c in credits if pattern.search(c.narration.upper())]
        wrong = [c for c in hits if c.matched_settlement]
        result = Backtest(
            rule_id=candidate.rule_id,
            batch=batch,
            closed=len(hits) - len(wrong),
            clean=not wrong,
        )
        if wrong:
            result.why = (
                f"{len(wrong)} credit(s) with this word did go with a settlement"
            )
            result.detail = [c.fact_id for c in wrong]
        out.append(result)
    return out
