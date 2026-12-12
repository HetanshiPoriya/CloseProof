"""`make trapset` - score CloseProof on the decoys alone.

The trap score is reported on its own because it measures something the
match rate cannot: not how much CloseProof solves, but whether it ever
answers when it should not. The target is 100%, and anything else is a
wrong match waiting to happen on real data.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

from generator.trapset import build
from run import reconcile

RESULTS_DIR = Path("eval/results")


@dataclass
class DecoyResult:
    id: str
    kind: str
    expect: str
    honoured: bool
    what_happened: str
    note: str = ""

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "expect": self.expect,
            "honoured": self.honoured,
            "what_happened": self.what_happened,
            "note": self.note,
        }


@dataclass
class TrapSetScore:
    decoys: list[DecoyResult] = field(default_factory=list)
    unknowns: int = 0
    wrong_matches: int = 0
    rejected: int = 0
    seconds: float = 0.0

    @property
    def honoured(self) -> int:
        return sum(1 for d in self.decoys if d.honoured)

    @property
    def score(self) -> float:
        return 0.0 if not self.decoys else round(100 * self.honoured / len(self.decoys), 2)

    def to_json(self) -> dict:
        return {
            "system": "closeproof",
            "decoys": [d.to_json() for d in self.decoys],
            "decoy_count": len(self.decoys),
            "honoured": self.honoured,
            "trap_score": self.score,
            "wrong_matches": self.wrong_matches,
            "unknowns": self.unknowns,
            "rejected": self.rejected,
            "seconds": round(self.seconds, 3),
        }


def score_trapset(batch_dir: str | Path, out_dir: str | Path | None = None) -> TrapSetScore:
    batch = Path(batch_dir)
    key = json.loads((batch / "answer_key.json").read_text(encoding="utf-8"))
    if key.get("kind") != "trapset":
        raise SystemExit(f"{batch} is not the trap set")

    report, store, queue, _journal = reconcile(batch, out_dir=out_dir)
    matches = store.matches("settlement->bank_credit")
    certificates = {c["cert_id"]: c for c in store.certificates(verdict="ACCEPTED")}

    score = TrapSetScore(
        unknowns=len(queue.unknowns), rejected=report.rejected, seconds=report.seconds
    )

    for decoy in key["decoys"]:
        rows = set(decoy.get("rows", []))
        credits = set(decoy.get("credits", []))
        touching = [
            m
            for m in matches
            if m["right_fact"] in credits
            or m["left_fact"] in rows
            or _members(certificates, m) & rows
        ]

        if decoy["expect"] == "no_match":
            honoured = not touching
            what = (
                "refused, as it must"
                if honoured
                else "MATCHED: " + "; ".join(
                    f"{m['left_fact']} -> {m['right_fact']}" for m in touching
                )
            )
        else:
            honoured, what = _exact_only(decoy, touching, certificates)

        score.decoys.append(
            DecoyResult(
                id=decoy["id"],
                kind=decoy["kind"],
                expect=decoy["expect"],
                honoured=honoured,
                what_happened=what,
                note=decoy["note"],
            )
        )

    score.wrong_matches = sum(1 for d in score.decoys if not d.honoured)
    store.close()
    return score


def _members(certificates: dict, match: dict) -> set[str]:
    cert = certificates.get(match["cert_id"])
    if cert is None:
        return set()
    return {term["fact_id"] for term in cert["terms"]}


def _exact_only(decoy: dict, touching: list[dict], certificates: dict) -> tuple[bool, str]:
    """There is a right answer here, and only it may be accepted."""
    if "pairs" in decoy:
        wanted = {
            pair["credit"]: f"settlement:{pair['settlement_id']}"
            for pair in decoy["pairs"]
        }
        got = {m["right_fact"]: m["left_fact"] for m in touching}
        if got == wanted:
            return True, f"matched all {len(wanted)} the right way round"
        return False, f"expected {wanted}, got {got}"

    wanted_rows = set(decoy.get("members", []))
    credits = set(decoy.get("credits", []))
    for match in touching:
        if match["right_fact"] not in credits:
            return False, f"matched the wrong credit: {match['right_fact']}"
        if _members(certificates, match) != wanted_rows:
            return False, (
                "matched the wrong group: "
                f"{sorted(_members(certificates, match))}"
            )
    if not touching:
        return False, "matched nothing, though one group does fit exactly"
    return True, f"matched the one group that fits ({len(wanted_rows)} rows)"


def _print(score: TrapSetScore) -> None:
    print("CloseProof trap set")
    print()
    for decoy in score.decoys:
        mark = "ok  " if decoy.honoured else "FAIL"
        print(f"  {mark}  {decoy.id}  {decoy.kind:<26} {decoy.what_happened}")
    print()
    print(
        f"  trap score {score.score:.0f}%  "
        f"({score.honoured} of {len(score.decoys)} decoys honoured)  "
        f"wrong matches {score.wrong_matches}  unknowns {score.unknowns}"
    )
    print()
    for decoy in score.decoys:
        print(f"  {decoy.id}: {decoy.note}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.trapset")
    parser.add_argument("--out", default="data/trapset", help="where to build it")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    build(args.out)
    score = score_trapset(args.out, out_dir=Path("out") / "trapset")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "trapset.json").write_text(
        json.dumps(score.to_json(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    if not args.quiet:
        _print(score)
    return 0 if score.score == 100.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
