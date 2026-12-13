"""`python -m learn` - learn from past batches, and show the working.

    make learn                       # seeds 1-5, the development seeds

The run is a loop over batches, oldest first, and it is deliberately
boring:

    for each batch:
        observe it
        propose candidates from everything observed so far
        backtest each candidate on this batch
        write the result to the ledger
        promote anything with three clean runs behind it

Nothing is learned from the reporting seeds. 100-104 exist to be scored
on, and a rule learned from them would make every number on them
meaningless.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.score import _batch_for

from .backtest import backtest_match_rule, backtest_outside_pattern
from .ledger import SHADOW_BATCHES, Ledger
from .observe import Evidence, observe
from .propose import propose
from .rules import write_learned

# The seeds the project develops on. The reporting seeds are 100-104 and
# the learner refuses to touch them.
LEARN_SEEDS = (1, 2, 3, 4, 5)
REPORT_SEEDS = (100, 101, 102, 103, 104)


class LearnError(ValueError):
    pass


def learn(
    seeds: tuple[int, ...] = LEARN_SEEDS,
    n: int = 300,
    difficulty: str = "hard",
    days: int = 45,
    ledger_path: str | Path | None = None,
) -> dict:
    forbidden = sorted(set(seeds) & set(REPORT_SEEDS))
    if forbidden:
        raise LearnError(
            "the learner will not read the reporting seeds "
            f"({', '.join(map(str, forbidden))}): every number we publish is "
            "measured on them, and a rule learned from them would be worth "
            "nothing"
        )

    ledger = Ledger.load(ledger_path) if ledger_path else Ledger.load()
    so_far = Evidence()
    history: list[dict] = []

    for seed in seeds:
        batch = _batch_for(seed, n, difficulty, days)
        fresh = observe([batch])
        so_far.batches.extend(fresh.batches)
        so_far.credits.extend(fresh.credits)

        candidates = propose(so_far)
        step = {
            "batch": batch.name,
            "credits_seen": len(so_far.credits),
            "candidates": [c.rule_id for c in candidates],
            "results": [],
            "promoted": [],
        }

        for candidate in candidates:
            entry = ledger.see(candidate)
            if entry.retired:
                continue
            if candidate.kind == "match_rule":
                result = backtest_match_rule(candidate, batch).to_json()
            else:
                runs = backtest_outside_pattern(candidate, fresh)
                result = runs[-1].to_json() if runs else {"clean": False, "closed": 0}
            ledger.record(candidate.rule_id, result)
            step["results"].append({"rule_id": candidate.rule_id, **result})

        step["retired"] = []
        for entry in list(ledger.shadowed):
            if entry.ready:
                ledger.promote(entry.rule_id)
                step["promoted"].append(entry.rule_id)
            elif entry.idle:
                ledger.retire(
                    entry.rule_id,
                    f"{entry.clean_runs} clean backtests and not one case "
                    "closed: the rules it would add are already covered",
                )
                step["retired"].append(entry.rule_id)

        history.append(step)

    write_learned(
        [
            dict(entry.body)
            for entry in sorted(ledger.enabled, key=lambda e: e.rule_id)
            if entry.kind == "match_rule"
        ]
    )
    ledger.save()

    return {
        "seeds": list(seeds),
        "size": n,
        "difficulty": difficulty,
        "shadow_batches_required": SHADOW_BATCHES,
        "evidence": so_far.to_json(),
        "history": history,
        "enabled": [e.to_json() for e in sorted(ledger.enabled, key=lambda x: x.rule_id)],
        "shadowed": [
            e.to_json() for e in sorted(ledger.shadowed, key=lambda x: x.rule_id)
        ],
        "retired": [
            e.to_json()
            for e in sorted(ledger.entries.values(), key=lambda x: x.rule_id)
            if e.retired
        ],
        "ledger": str(ledger.path),
    }


def _print(results: dict) -> None:
    print(
        f"CloseProof rule learner  seeds={results['seeds']}  "
        f"size={results['size']}  difficulty={results['difficulty']}"
    )
    print(
        f"  shadow mode: {results['shadow_batches_required']} clean backtests "
        "before a rule may publish anything"
    )
    print()
    evidence = results["evidence"]
    print(
        f"  observed {evidence['credits']} bank credits over "
        f"{len(evidence['batches'])} batches: {evidence['matched']} went with a "
        f"settlement, {evidence['unmatched']} did not"
    )
    if evidence["words_only_on_unmatched_credits"]:
        words = ", ".join(
            f"{word} ({count})"
            for word, count in list(
                evidence["words_only_on_unmatched_credits"].items()
            )[:6]
        )
        print(f"  words seen only on credits nothing explained: {words}")
    if evidence["utr_prefix_lengths_seen"]:
        print(
            "  UTR characters the bank text actually showed: "
            + ", ".join(
                f"{length} chars x{count}"
                for length, count in evidence["utr_prefix_lengths_seen"].items()
            )
        )
    print()

    header = f"{'batch':<22} {'rule':<26} {'clean':>6} {'closed':>7} {'why':<40}"
    print(header)
    print("-" * len(header))
    for step in results["history"]:
        for result in step["results"]:
            print(
                f"{step['batch']:<22} {result['rule_id']:<26} "
                f"{'yes' if result['clean'] else 'NO':>6} "
                f"{result.get('closed', 0):>7} {result.get('why', '')[:40]:<40}"
            )
        for rule_id in step["promoted"]:
            print(f"{step['batch']:<22} {rule_id:<26} {'PROMOTED':>6}")
        for rule_id in step.get("retired", []):
            print(f"{step['batch']:<22} {rule_id:<26} {'retired':>6}")
    print()

    print(f"  enabled   {len(results['enabled'])}")
    for entry in results["enabled"]:
        print(
            f"    {entry['rule_id']:<26} {entry['clean_runs']} clean runs, "
            f"{entry['closed']} cases closed"
        )
    print(f"  shadowed  {len(results['shadowed'])}")
    for entry in results["shadowed"]:
        print(
            f"    {entry['rule_id']:<26} {entry['clean_runs']} clean runs, "
            f"{entry['closed']} cases closed"
        )
    if results.get("retired"):
        print(f"  retired   {len(results['retired'])}")
        for entry in results["retired"]:
            print(f"    {entry['rule_id']:<26} {entry['retired_because']}")
    print()
    print(f"  ledger written to {results['ledger']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m learn",
        description="Learn rules from past batches, with a backtest and shadow mode",
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=list(LEARN_SEEDS))
    parser.add_argument("--n", type=int, default=300)
    parser.add_argument("--difficulty", default="hard")
    parser.add_argument("--days", type=int, default=45)
    parser.add_argument("--json", action="store_true", help="print the full result")
    args = parser.parse_args(argv)

    results = learn(
        seeds=tuple(args.seeds), n=args.n, difficulty=args.difficulty, days=args.days
    )
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        _print(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
