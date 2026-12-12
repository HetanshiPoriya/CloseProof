"""`make tamper` - what the gate is actually for.

On planted data the tiers never propose a wrong match, so switching the
verifier off changes no score. That is a real result and the baselines
table reports it. It is also not the question the gate answers.

The gate answers: *is this certificate still true?* A reconciliation is
read days later, after someone re-exported a report, a fee column was
corrected, a row was removed. CloseProof re-reads the source files and
re-adds every sum itself, so a certificate that was true on Monday is
refused on Tuesday if the row behind it has changed.

This experiment measures that. One batch is loaded into the fact store.
The files are then edited the way a re-export edits them. Nothing else
changes - the same proposals, the same verifier - and we count what the
gate catches.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ingest import load_batch
from match import MatchEngine
from match.index import FactIndex
from store import open_store
from verifier import Verifier

from .score import RESULTS_DIR, _batch_for


@dataclass
class TamperResult:
    kind: str
    rows_changed: int
    certificates: int
    refused: int = 0
    by_check: dict[str, int] = field(default_factory=dict)

    @property
    def caught_rate(self) -> float:
        return 0.0 if self.certificates == 0 else round(
            100 * self.refused / self.certificates, 2
        )

    def to_json(self) -> dict:
        return {
            "kind": self.kind,
            "rows_changed": self.rows_changed,
            "certificates": self.certificates,
            "refused": self.refused,
            "by_check": dict(sorted(self.by_check.items())),
        }


def _edit(path: Path, column: str, how, limit: int) -> int:
    """Change a column in the first `limit` rows that have one."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    changed = 0
    for row in rows:
        if changed >= limit:
            break
        before = row.get(column, "")
        after = how(before)
        if after is None or str(after) == str(before):
            continue
        row[column] = str(after)
        changed += 1
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return changed


def _bump(before: str):
    try:
        value = int(before)
    except (TypeError, ValueError):
        return None
    return value + 100 if value else None


def _drop_rows(path: Path, limit: int) -> int:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    kept = rows[limit:]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(kept)
    return len(rows) - len(kept)


TAMPERS = {
    "a fee column corrected after the fact": (
        lambda batch: _edit(batch / "settlement_recon.csv", "fee", _bump, 10)
    ),
    "an order re-exported at a different total": (
        lambda batch: _edit(batch / "orders.csv", "amount_paise", _bump, 10)
    ),
    "the first rows of the settlement report lost": (
        lambda batch: _drop_rows(batch / "settlement_recon.csv", 10)
    ),
}


def run(batch_dir: str | Path, work: str | Path) -> list[TamperResult]:
    """For each kind of edit: how many certificates the gate refuses."""
    source = Path(batch_dir)
    work = Path(work)
    out: list[TamperResult] = []

    for kind, tamper in TAMPERS.items():
        batch = work / kind.replace(" ", "_")
        if batch.exists():
            shutil.rmtree(batch)
        batch.mkdir(parents=True)
        for path in source.glob("*"):
            if path.is_file():
                (batch / path.name).write_bytes(path.read_bytes())

        store = open_store("sqlite+pysqlite:///:memory:", fresh=True)
        load_batch(store, batch)
        proposals = MatchEngine(FactIndex.build(store)).run().proposals

        # the files change underneath us, after the facts were loaded
        changed = tamper(batch)

        verifier = Verifier(store, batch)
        result = TamperResult(
            kind=kind, rows_changed=changed, certificates=len(proposals)
        )
        for proposal in proposals:
            verdict = verifier.verify(proposal)
            if not verdict.accepted:
                result.refused += 1
                check = verdict.failed_check or "unknown"
                result.by_check[check] = result.by_check.get(check, 0) + 1
        out.append(result)
        store.close()
    return out


def _print(results: list[TamperResult]) -> None:
    print("CloseProof: what the verifier catches when the files change")
    print()
    header = f"{'edit':<48} {'rows':>5} {'certs':>6} {'refused':>8}"
    print(header)
    print("-" * len(header))
    for result in results:
        print(
            f"{result.kind:<48} {result.rows_changed:>5} "
            f"{result.certificates:>6} {result.refused:>8}"
        )
    print()
    for result in results:
        for check, count in result.to_json()["by_check"].items():
            print(f"  {result.kind:<48} {check:<22} {count}")
    print()
    print(
        "  With the gate off, every one of those certificates is published as\n"
        "  proved. That is what the verifier is for: not catching the tiers\n"
        "  out, but refusing to stand behind a sum it can no longer re-add."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.tamper",
        description="Change the files under a loaded fact store and count refusals",
    )
    parser.add_argument("--seed", type=int, default=100)
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--difficulty", default="medium")
    parser.add_argument("--days", type=int, default=45)
    args = parser.parse_args(argv)

    batch = _batch_for(args.seed, args.n, args.difficulty, args.days)
    results = run(batch, Path("out") / "tamper")
    _print(results)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "tamper.json"
    path.write_text(
        json.dumps(
            {
                "batch": str(batch),
                "results": [r.to_json() for r in results],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print()
    print(f"written to {path}")
    # every edit must be caught by something, or the gate is not a gate
    return 0 if all(r.refused > 0 for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
