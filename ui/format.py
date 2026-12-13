"""Turning stored records into what a screen shows.

Kept apart from the Streamlit code so the tests can check the wording
and the arithmetic without starting a browser.
"""

from __future__ import annotations

from common.money import rupees

SCREENS = ("Overview", "Exception queue", "Certificate", "Rules", "Q&A")

OPEN = ("UNEXPLAINED", "AMBIGUOUS")

STATUS_MARK = {
    "DIAGNOSED": "named",
    "UNEXPLAINED": "unknown",
    "AMBIGUOUS": "more than one story fits",
    "ACCEPTED": "accepted",
    "REJECTED": "refused",
}


def headline(report: dict) -> list[tuple[str, str, str]]:
    """The numbers across the top: label, value, and what it means."""
    totals = report.get("totals") or {}
    accepted = int(totals.get("accepted", 0))
    proposals = int(totals.get("proposals", 0) or 0)
    rejected = int(totals.get("rejected", 0))
    unknowns = int(totals.get("unknowns", 0))
    money = totals.get("money") or {}
    return [
        (
            "Matches certified",
            f"{accepted:,}",
            f"of {proposals:,} proposed; each one has a certificate the "
            "verifier re-checked from the rows",
        ),
        (
            "Refused",
            f"{rejected:,}",
            "proposals the verifier would not sign. A refused match is "
            "never shown as a match",
        ),
        (
            "Honest unknowns",
            f"{unknowns:,}",
            "rows CloseProof could not prove anything about, listed in full "
            "rather than guessed at",
        ),
        (
            "Bank money certified",
            f"INR {rupees(int(money.get('certified_paise', 0)))}",
            f"of INR {rupees(int(money.get('bank_credited_paise', 0)))} that "
            "actually reached the bank",
        ),
    ]


def exception_rows(exceptions: list[dict]) -> list[dict]:
    """The exception queue as a table, largest amount first."""
    rows = [
        {
            "Exception": e["exc_id"],
            "Status": STATUS_MARK.get(e["status"], e["status"]),
            "Reason": e["reason_code"],
            "Amount (INR)": rupees(abs(int(e["paise"]))),
            "paise": abs(int(e["paise"])),
            "Rows": ", ".join(e.get("rows") or []),
            "What happened": e["explanation"],
            "What to do": e["suggested_action"],
            "Certificate": e.get("cert_id") or "",
        }
        for e in exceptions
    ]
    return sorted(rows, key=lambda r: r["paise"], reverse=True)


def by_reason(exceptions: list[dict]) -> list[dict]:
    """How many of each reason code, and how much money they cover."""
    seen: dict[str, dict] = {}
    for exc in exceptions:
        row = seen.setdefault(
            exc["reason_code"], {"Reason": exc["reason_code"], "Cases": 0, "paise": 0}
        )
        row["Cases"] += 1
        row["paise"] += abs(int(exc["paise"]))
    out = sorted(seen.values(), key=lambda r: r["Cases"], reverse=True)
    for row in out:
        row["Amount (INR)"] = rupees(row["paise"])
    return out


def term_rows(lines, target_paise: int, residual_paise: int = 0) -> list[dict]:
    """The certificate's equation, one row per term, with a total."""
    rows = []
    for line in lines:
        rows.append(
            {
                "Row": line.label,
                "Fact": line.fact_id,
                "Field": line.field,
                "Sign": "+" if line.sign > 0 else "-",
                "Amount (INR)": rupees(line.paise),
                "paise": line.signed_paise,
            }
        )
    total = sum(r["paise"] for r in rows)
    if residual_paise:
        rows.append(
            {
                "Row": "rounding",
                "Fact": "declared on the certificate",
                "Field": "residual",
                "Sign": "+" if residual_paise > 0 else "-",
                "Amount (INR)": rupees(abs(residual_paise)),
                "paise": residual_paise,
            }
        )
        total += residual_paise
    rows.append(
        {
            "Row": "total",
            "Fact": "",
            "Field": "",
            "Sign": "=",
            "Amount (INR)": rupees(total),
            "paise": total,
        }
    )
    rows.append(
        {
            "Row": "the amount being explained",
            "Fact": "",
            "Field": "",
            "Sign": "=",
            "Amount (INR)": rupees(target_paise),
            "paise": target_paise,
        }
    )
    return rows


def balances(lines, target_paise: int, residual_paise: int = 0) -> bool:
    return sum(l.signed_paise for l in lines) + residual_paise == target_paise


def rule_rows(entries: list) -> list[dict]:
    """The learned rules, with their backtest record and status."""
    out = []
    for entry in entries:
        if entry.retired:
            status = "retired"
            why = entry.retired_because
        elif entry.enabled:
            status = "live"
            why = f"promoted on {entry.enabled_on}"
        else:
            status = "shadow"
            why = f"{entry.clean_runs} clean backtest(s); needs 3 and a case closed"
        out.append(
            {
                "Rule": entry.rule_id,
                "Kind": entry.kind.replace("_", " "),
                "Status": status,
                "Clean backtests": entry.clean_runs,
                "Cases closed": entry.closed,
                "Why": why,
                "First seen": entry.first_seen,
            }
        )
    return sorted(out, key=lambda r: (r["Status"], r["Rule"]))


def audit_rows(entries: list[dict], most: int = 50) -> list[dict]:
    return [
        {
            "#": int(e["seq"]),
            "When": str(e.get("at") or ""),
            "Who": e["actor"],
            "Did": e["action"],
            "To": e["subject"],
            "Entry hash": str(e["entry_hash"])[:12],
            "Previous": str(e["prev_hash"])[:12],
        }
        for e in entries[-most:]
    ]
