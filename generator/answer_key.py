"""Step 5: write the answer key, and prove it adds up.

The key is the whole point of the generator: without known right answers
no accuracy number means anything. It is never shown to CloseProof, only
to the evaluation script.

Before anything is written, the generator checks this identity for every
bank credit:

    ledger expected
      - expected fee and GST from the rate card
      + sum of planted delta_paise
      == the credit the bank actually shows

If that fails, the generator raises. A wrong answer key is worse than no
answer key.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import GENERATOR_VERSION, source_fingerprint
from .chaos import REASON_CODES
from .context import GenContext


class AnswerKeyError(AssertionError):
    """The planted data does not add up. Never write files in this state."""


@dataclass
class Reconciled:
    settlement_id: str
    credit_paise: int
    ledger_expected_paise: int
    baseline_fee_paise: int
    baseline_tax_paise: int
    planted_delta_paise: int

    @property
    def predicted_paise(self) -> int:
        return (
            self.ledger_expected_paise
            - self.baseline_fee_paise
            - self.baseline_tax_paise
            + self.planted_delta_paise
        )

    @property
    def gap_paise(self) -> int:
        """What a human sees first: books minus bank."""
        return self.ledger_expected_paise - self.credit_paise


def _unreadable_text_that_still_reads(ctx: GenContext) -> set[int]:
    """Planted NARRATION_GARBLED injections with nothing to find.

    The bank feed garbles the description, but the reference column is a
    separate field and sometimes still holds the UTR in full. Then the
    credit links by reference exactly as it would have done, and there is
    nothing a reconciliation can honestly report.
    """
    lines = {
        line.settlement_id: line for line in ctx.bank if line.settlement_id
    }
    cosmetic: set[int] = set()
    for injection in ctx.injections:
        if injection.code != "NARRATION_GARBLED":
            continue
        line = lines.get(injection.settlement_id)
        if line is None:
            continue
        utr = str(injection.extra.get("utr", ""))
        if utr and (utr == line.ref_no or utr in line.narration.upper()):
            cosmetic.add(id(injection))
            ctx.notes.append(
                f"{injection.settlement_id}: the bank text is garbled but its "
                "reference column still carries the UTR, so nothing is "
                "reportable and the injection is not counted"
            )
    return cosmetic


def _baseline(ctx: GenContext, settlement_id: str) -> tuple[int, int]:
    fee = tax = 0
    for payment in ctx.attributed_payments(settlement_id):
        if payment.order_id and payment.order_id in ctx.orders:
            fee += payment.expected_fee_paise
            tax += payment.expected_tax_paise
    return fee, tax


def _check(ctx: GenContext) -> dict[str, Reconciled]:
    by_settlement: dict[str, int] = {}
    for injection in ctx.injections:
        by_settlement[injection.settlement_id] = (
            by_settlement.get(injection.settlement_id, 0) + injection.delta_paise
        )

    credit_of_settlement = {
        line.settlement_id: line.credit_paise
        for line in ctx.bank
        if line.settlement_id
    }

    out: dict[str, Reconciled] = {}
    failures: list[str] = []
    for settlement in ctx.settlement_list():
        sid = settlement.settlement_id
        fee, tax = _baseline(ctx, sid)
        credit = credit_of_settlement.get(sid)
        if credit is None:
            # Razorpay sent no transfer for this batch; nothing to check.
            continue
        row = Reconciled(
            settlement_id=sid,
            credit_paise=credit,
            ledger_expected_paise=ctx.ledger_expected_paise(sid),
            baseline_fee_paise=fee,
            baseline_tax_paise=tax,
            planted_delta_paise=by_settlement.get(sid, 0),
        )
        if row.predicted_paise != row.credit_paise:
            failures.append(
                f"{sid}: expected credit {row.predicted_paise} but the bank shows "
                f"{row.credit_paise} (off by {row.credit_paise - row.predicted_paise} "
                f"paise); ledger {row.ledger_expected_paise}, fee {fee}, tax {tax}, "
                f"planted delta {row.planted_delta_paise}"
            )
        out[sid] = row

    if failures:
        raise AnswerKeyError(
            "the planted data does not add up for "
            f"{len(failures)} settlement(s):\n  " + "\n  ".join(failures[:10])
        )
    return out


def build(ctx: GenContext, unplanted: list[str]) -> dict:
    checked = _check(ctx)

    members: dict[str, list[str]] = {}
    held: dict[str, list[str]] = {}
    for row in ctx.recon:
        members.setdefault(row.settlement_id, []).append(row.entity_id)
        if row.on_hold:
            held.setdefault(row.settlement_id, []).append(row.entity_id)

    # A garbled description that still carries the UTR in the reference
    # column is not a problem anybody can see: the line links perfectly.
    # The answer key must not ask for it to be reported, or the score
    # would reward inventing problems.
    cosmetic = _unreadable_text_that_still_reads(ctx)

    planted: dict[str, list[dict]] = {}
    counts: dict[str, int] = {code: 0 for code in REASON_CODES}
    for injection in ctx.injections:
        if id(injection) in cosmetic:
            continue
        planted.setdefault(injection.settlement_id, []).append(injection.to_json())
        counts[injection.code] = counts.get(injection.code, 0) + 1

    bank_credits: dict[str, dict] = {}
    settlements_without_credit: dict[str, dict] = {}
    for settlement in ctx.settlement_list():
        sid = settlement.settlement_id
        record = {
            "settlement_id": sid,
            "settlement_utr": settlement.utr,
            "batch_date": settlement.batch_date.isoformat(),
            "settled_at": settlement.settled_at.isoformat(),
            "members": members.get(sid, []),
            "held_rows": held.get(sid, []),
            "planted": planted.get(sid, []),
        }
        checked_row = checked.get(sid)
        if settlement.bank_line_id is None or checked_row is None:
            settlements_without_credit[sid] = record
            continue
        record.update(
            {
                "credit_paise": checked_row.credit_paise,
                "ledger_expected_paise": checked_row.ledger_expected_paise,
                "expected_fee_paise": checked_row.baseline_fee_paise,
                "expected_tax_paise": checked_row.baseline_tax_paise,
                "gap_paise": checked_row.gap_paise,
                "planted_delta_paise": checked_row.planted_delta_paise,
            }
        )
        bank_credits[settlement.bank_line_id] = record

    orphans = sorted(
        pid for pid, payment in ctx.payments.items() if payment.is_orphan
    )
    duplicates = [
        {
            "order_id": order_id,
            "duplicate_of": ctx.orders[order_id].is_duplicate_of,
            "receipt": ctx.orders[order_id].receipt,
            "amount_paise": ctx.orders[order_id].amount_paise,
            "settlement_id": sid,
        }
        for order_id, sid in sorted(ctx.phantom_orders.items())
    ]
    non_razorpay = [
        line.line_id for line in ctx.bank if line.settlement_id is None
    ]

    key = {
        "generator": {
            "name": "closeproof-generator",
            "version": GENERATOR_VERSION,
            "fingerprint": source_fingerprint(),
        },
        "seed": ctx.cfg.seed,
        "config": ctx.cfg.to_json(),
        "rate_card_version": ctx.rate_card.version,
        "reason_codes": list(REASON_CODES),
        "bank_credits": bank_credits,
        "settlements_without_credit": settlements_without_credit,
        "orphans": orphans,
        "duplicate_orders": duplicates,
        "non_razorpay_bank_lines": non_razorpay,
        "traps": [trap.rows for trap in ctx.traps],
        "trap_details": [trap.to_json() for trap in ctx.traps],
        "planted_counts": counts,
        "unplanted_codes": sorted(unplanted),
        "totals": {
            "orders": len(ctx.orders),
            "payments": len(ctx.payments),
            "recon_rows": len(ctx.recon),
            "bank_lines": len(ctx.bank),
            "settlements": len(ctx.settlements),
            "bank_credits": len(bank_credits),
            "planted_problems": len(ctx.injections),
            "traps": len(ctx.traps),
            "gross_sales_paise": sum(o.amount_paise for o in ctx.orders.values()),
            "bank_credited_paise": sum(
                line.credit_paise for line in ctx.bank if line.settlement_id
            ),
            "total_gap_paise": sum(
                row["gap_paise"] for row in bank_credits.values()
            ),
        },
        "notes": list(ctx.notes),
    }
    return key
