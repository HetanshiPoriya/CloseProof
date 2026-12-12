"""Writing the outputs to disk.

JSON for machines, CSV for the exception queue, because that is what a
finance team opens.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

EXCEPTION_COLUMNS = [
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
]


def _json(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def write_outputs(
    out_dir: str | Path,
    report,
    queue,
    journal: list,
    certificates: list[dict],
    audit_entries: list[dict],
) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    _json(out / "run_report.json", report.to_json())
    _json(out / "exceptions.json", queue.to_json())
    _json(out / "journal_entries.json", [e.to_json() for e in journal])
    _json(out / "certificates.json", certificates)
    _json(out / "audit_log.json", audit_entries)

    with (out / "exceptions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=EXCEPTION_COLUMNS, lineterminator="\n"
        )
        writer.writeheader()
        for item in queue.to_json():
            row = {key: item.get(key, "") for key in EXCEPTION_COLUMNS}
            row["rows"] = " ".join(item.get("rows", []))
            writer.writerow(row)

    return out
