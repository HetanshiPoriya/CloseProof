"""Collect the exception queue of the published runs into one file.

The submission checklist asks for the full exception list for the
reported seeds to be committed, and it means the list, not a count. This
reads the run directories named in the published result files, so the
committed list comes from the same runs as the committed numbers rather
than from a fresh run that might differ.

    python -m eval.exception_list --difficulty medium
    python -m eval.exception_list --difficulty hard

Each exception carries what the answer key says about it where the
scorer recorded that, so a reader can see not just what CloseProof said
but whether it was right.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

RESULTS = Path("eval/results")
COLUMNS = [
    "seed",
    "exc_id",
    "status",
    "reason_code",
    "amount_inr",
    "paise",
    "rows",
    "explanation",
    "suggested_action",
    "cert_id",
    "link",
    "answer_key_says",
]


class MissingRun(RuntimeError):
    """A published run directory is not on disk any more."""


def collect(difficulty: str, results: Path = RESULTS) -> list[dict]:
    """Every exception of every reporting seed, in one list."""
    published = results / f"closeproof_{difficulty}_500.json"
    if not published.exists():
        raise MissingRun(
            f"{published} is not there: run `python -m eval.score "
            f"--difficulty {difficulty}` first"
        )
    report = json.loads(published.read_text(encoding="utf-8"))

    rows: list[dict] = []
    for seed_report in report["seeds"]:
        out = Path(str(seed_report["out_dir"]).replace("\\", "/"))
        queue = out / "exceptions.json"
        if not queue.exists():
            raise MissingRun(
                f"{queue} is not there, so the published list cannot be "
                f"rebuilt from the published run: run `python -m eval.score "
                f"--difficulty {difficulty}` again"
            )
        verdicts = {
            item["exc_id"]: item.get("expected", "")
            for item in seed_report.get("unknowns", [])
        }
        for exc in json.loads(queue.read_text(encoding="utf-8")):
            rows.append(
                {
                    "seed": seed_report["seed"],
                    "exc_id": exc["exc_id"],
                    "status": exc["status"],
                    "reason_code": exc["reason_code"],
                    "amount_inr": exc.get("amount_inr", ""),
                    "paise": exc["paise"],
                    "rows": " ".join(exc.get("rows") or []),
                    "explanation": exc["explanation"],
                    "suggested_action": exc["suggested_action"],
                    "cert_id": exc.get("cert_id") or "",
                    "link": exc.get("link") or "",
                    "answer_key_says": verdicts.get(exc["exc_id"], ""),
                }
            )
    return rows


def write(difficulty: str, rows: list[dict], results: Path = RESULTS) -> tuple[Path, Path]:
    results.mkdir(parents=True, exist_ok=True)
    csv_path = results / f"exceptions_{difficulty}_500.csv"
    md_path = results / f"exceptions_{difficulty}_500.md"

    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    unknown = [r for r in rows if r["status"] in ("UNEXPLAINED", "AMBIGUOUS")]
    by_code: dict[str, int] = {}
    for row in rows:
        by_code[row["reason_code"]] = by_code.get(row["reason_code"], 0) + 1

    lines = [
        f"# Every exception, {difficulty} difficulty",
        "",
        "Seeds 100-104, 500 records each: the complete queue from the same "
        "runs that produced the published numbers, not a summary of it.",
        "",
        f"{len(rows)} exceptions in all, of which {len(unknown)} are honest "
        "unknowns - cases CloseProof would not guess at.",
        "",
        "| Reason code | Cases |",
        "| --- | --- |",
    ]
    for code in sorted(by_code, key=lambda c: (-by_code[c], c)):
        lines.append(f"| `{code}` | {by_code[code]} |")
    lines += [
        "",
        "## The honest unknowns, in full",
        "",
        "| Seed | Exception | Amount (INR) | Rows | What CloseProof said | What the answer key says |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in unknown:
        lines.append(
            f"| {row['seed']} | {row['exc_id']} | {row['amount_inr']} | "
            f"{row['rows']} | {row['explanation']} | "
            f"{row['answer_key_says'] or 'not recorded'} |"
        )
    lines += [
        "",
        f"The whole queue, one row per exception, is in "
        f"[{csv_path.name}]({csv_path.name}).",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return csv_path, md_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.exception_list",
        description="Write the full exception list of the published runs",
    )
    parser.add_argument("--difficulty", default="medium", choices=("easy", "medium", "hard"))
    parser.add_argument("--all", action="store_true", help="medium and hard")
    args = parser.parse_args(argv)

    wanted = ["medium", "hard"] if args.all else [args.difficulty]
    for difficulty in wanted:
        rows = collect(difficulty)
        csv_path, md_path = write(difficulty, rows)
        unknown = sum(1 for r in rows if r["status"] in ("UNEXPLAINED", "AMBIGUOUS"))
        print(
            f"{difficulty}: {len(rows)} exceptions, {unknown} honest unknowns "
            f"-> {csv_path} and {md_path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
