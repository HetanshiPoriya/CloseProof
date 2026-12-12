"""`make baselines` - the same data, five systems, one table.

A match rate on its own says nothing: a system that answers everything
scores well until you count how often it is wrong. So every system here
reconciles the same planted batches and is scored by the same scorer,
and the table shows wrong matches beside the match rate.

    rules_only            keys and rules; no subset-sum, no explanation
    no_detective          the three tiers, but gaps are left unexplained
    no_verifier           everything, with the gate switched off
    llm_only              a model matches the credits, nothing checks it
    closeproof_llm_words  CloseProof, with the wording coming from a model
    closeproof            CloseProof

Two rows need saying out loud rather than hiding in a footnote:

  - `llm_only` needs a provider. With none configured it is reported as
    not run, never as a number.
  - `closeproof_llm_words` must produce *identical* figures to
    `closeproof`, because the model only writes sentences. If that row
    ever differs, a model has reached the money and something is wrong.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from run import Setup

from . import llm_only
from .score import (
    REPORT_SEEDS,
    RESULTS_DIR,
    _batch_for,
    score_batch,
)

SETUPS = (
    Setup("rules_only", tiers=("tier1", "tier2"), detective=False),
    Setup("no_detective", detective=False),
    Setup("no_verifier", verify=False),
    Setup("closeproof"),
)

NOTES = {
    "rules_only": "keys and rules only: no subset-sum, no gap detective",
    "no_detective": "the three tiers, with every gap left unexplained",
    "no_verifier": "the same proposals, with nothing checking them",
    "llm_only": "a model matches each credit; nothing verifies the answer",
    "closeproof_llm_words": "CloseProof, with a model writing the sentences",
    "closeproof": "the whole system",
}


def _wording_setup():
    """CloseProof with a model supplying the wording.

    A real provider is used when one is configured. With none, a stand-in
    answers from a dictionary - which still exercises the whole path,
    because what is being tested is that wording cannot change money.
    """
    from detective.llm import LLM, FakeLLM

    if llm_only.available():
        return Setup("closeproof_llm_words", llm=LLM.from_env())
    stand_in = FakeLLM(
        {
            "FEE_ON_REFUND": (
                "{settlement} is {amount} short because the gateway kept its "
                "fee and GST on a payment that was refunded in full ({rows})."
            ),
            "ROUNDING": (
                "{settlement} is {amount} out, which is a rounding difference "
                "and not missing money ({rows})."
            ),
        }
    )
    return Setup("closeproof_llm_words", llm=stand_in)


def run_baselines(
    seeds: tuple[int, ...] = REPORT_SEEDS,
    n: int = 500,
    difficulty: str = "medium",
    days: int = 45,
) -> dict:
    batches = [_batch_for(seed, n, difficulty, days) for seed in seeds]
    rows: list[dict] = []

    for setup in SETUPS + (_wording_setup(),):
        scores = [
            score_batch(
                batch,
                out_dir=Path("out") / f"baseline_{setup.name}_{batch.name}",
                setup=setup,
            )
            for batch in batches
        ]
        rows.append(_row(setup.name, scores))

    # the LLM-only baseline, which does not go through the pipeline
    results = [llm_only.run(batch) for batch in batches]
    if any(r is None for r in results):
        rows.insert(
            3,
            {
                "system": "llm_only",
                "ran": False,
                "why": (
                    "no LLM provider configured: set CLOSEPROOF_LLM and "
                    "ANTHROPIC_API_KEY to run this row"
                ),
                "note": NOTES["llm_only"],
            },
        )
    else:
        rows.insert(
            3,
            {
                "system": "llm_only",
                "ran": True,
                "match_rate": round(
                    sum(r.match_rate for r in results) / len(results), 2
                ),
                "wrong_matches": sum(r.wrong for r in results),
                "unknowns": sum(r.unknown for r in results),
                "calls": sum(r.calls for r in results),
                "note": NOTES["llm_only"],
                "seeds": [r.to_json() for r in results],
            },
        )

    return {
        "summary": {
            "seeds": list(seeds),
            "size": n,
            "difficulty": difficulty,
            "systems": [row["system"] for row in rows],
        },
        "systems": rows,
    }


def _row(name: str, scores: list) -> dict:
    worst = min(scores, key=lambda s: (s.match_rate, -s.wrong_matches))
    return {
        "system": name,
        "ran": True,
        "match_rate": round(sum(s.match_rate for s in scores) / len(scores), 2),
        "worst_match_rate": worst.match_rate,
        "wrong_matches": sum(s.wrong_matches for s in scores),
        "unknowns": sum(len(s.unknowns) for s in scores),
        "diagnosed": sum(
            counts["diagnosed"] for s in scores for counts in s.diagnosis.values()
        ),
        "planted": sum(
            counts["planted"] for s in scores for counts in s.diagnosis.values()
        ),
        "wrongly_named": sum(
            counts["wrongly_named"] for s in scores for counts in s.diagnosis.values()
        ),
        "trap_score": round(sum(s.trap_score for s in scores) / len(scores), 2),
        # what the gate turned down. For `no_verifier` this is zero by
        # definition: there was no gate to turn anything down.
        "refused_matches": sum(s.rejected for s in scores),
        "refused_explanations": sum(s.refused_explanations for s in scores),
        "records_per_second": round(
            sum(s.records_per_second for s in scores) / len(scores), 1
        ),
        "note": NOTES.get(name, ""),
        "seeds": [s.to_json() for s in scores],
    }


def _print(results: dict) -> None:
    summary = results["summary"]
    print(
        f"CloseProof baselines  seeds={summary['seeds']}  "
        f"size={summary['size']}  difficulty={summary['difficulty']}"
    )
    print()
    header = (
        f"{'system':<22} {'match':>7} {'wrong':>6} {'named':>11} {'wrongly':>8} "
        f"{'traps':>6} {'unknown':>8} {'refused':>8} {'rec/s':>7}"
    )
    print(header)
    print("-" * len(header))
    for row in results["systems"]:
        if not row.get("ran"):
            print(f"{row['system']:<22} {'not run':>7}  {row['why']}")
            continue
        named = f"{row.get('diagnosed', 0)}/{row.get('planted', 0)}"
        print(
            f"{row['system']:<22} {row['match_rate']:>6.2f}% "
            f"{row['wrong_matches']:>6} {named:>11} "
            f"{row.get('wrongly_named', 0):>8} {row.get('trap_score', 0):>5.0f}% "
            f"{row['unknowns']:>8} "
            f"{row.get('refused_matches', 0) + row.get('refused_explanations', 0):>8} "
            f"{row['records_per_second']:>7.0f}"
        )
    print()
    for row in results["systems"]:
        print(f"  {row['system']:<22} {row['note']}")

    full = next(
        (r for r in results["systems"] if r["system"] == "closeproof"), None
    )
    words = next(
        (r for r in results["systems"] if r["system"] == "closeproof_llm_words"), None
    )
    if full and words:
        same = all(
            full.get(field) == words.get(field)
            for field in ("match_rate", "wrong_matches", "unknowns", "diagnosed")
        )
        print()
        print(
            "  wording from a model changed the numbers: "
            + ("no, as it must not" if same else "YES - something is wrong")
        )


def _write(results: dict) -> Path:
    summary = results["summary"]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"baselines_{summary['difficulty']}_{summary['size']}"
    (RESULTS_DIR / f"{stem}.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8"
    )

    lines = [
        f"# Baselines: {summary['difficulty']}, {summary['size']} records, "
        f"seeds {summary['seeds']}",
        "",
        "| System | Match rate | Wrong matches | Reasons named | Wrongly named "
        "| Trap score | Unknowns | Refused by the gate | Records/s |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in results["systems"]:
        if not row.get("ran"):
            lines.append(
                f"| `{row['system']}` | not run | - | - | - | - | - | - | - |"
            )
            continue
        lines.append(
            f"| `{row['system']}` | {row['match_rate']:.2f}% | "
            f"**{row['wrong_matches']}** | {row.get('diagnosed', 0)} / "
            f"{row.get('planted', 0)} | {row.get('wrongly_named', 0)} | "
            f"{row.get('trap_score', 0):.0f}% | {row['unknowns']} | "
            f"{row.get('refused_matches', 0) + row.get('refused_explanations', 0)} | "
            f"{row['records_per_second']:.0f} |"
        )
    lines += ["", "## What each system is", ""]
    for row in results["systems"]:
        note = row["note"]
        if not row.get("ran"):
            note = f"{note} - **not run**: {row['why']}"
        lines.append(f"- `{row['system']}`: {note}")
    path = RESULTS_DIR / f"{stem}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.baselines",
        description="Score every system on the same batches",
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=list(REPORT_SEEDS))
    parser.add_argument("--n", type=int, default=500)
    parser.add_argument("--difficulty", default="medium")
    parser.add_argument("--days", type=int, default=45)
    args = parser.parse_args(argv)

    results = run_baselines(
        seeds=tuple(args.seeds), n=args.n, difficulty=args.difficulty, days=args.days
    )
    _print(results)
    path = _write(results)
    print()
    print(f"written to {path} and {path.with_suffix('.json')}")

    wrong = {
        row["system"]: row["wrong_matches"]
        for row in results["systems"]
        if row.get("ran")
    }
    return 0 if wrong.get("closeproof", 1) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
