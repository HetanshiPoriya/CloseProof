"""The exception queue.

One row per case a person has to look at, with the paise, the rows
involved and what to do about it. Nothing is hidden and nothing is
rounded away: a case CloseProof cannot explain is listed as unexplained,
which is the whole point.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.money import rupees

# What to do about each kind of case. Phase 2 can prove five reason codes
# from keys and the rate card alone; the rest wait for the gap detective,
# and until then they are listed honestly as unexplained.
ACTIONS = {
    "DUPLICATE_ORDER": (
        "Cancel the duplicate order in the shop's system. No money is missing: "
        "one payment was taken, and the books expect it twice."
    ),
    "ORPHAN_PAYMENT": (
        "Create the missing order from this payment, or refund the customer. "
        "The money is in the bank with nothing to book it against."
    ),
    "CAPTURE_DIFFERS_FROM_ORDER": (
        "Check the discount or coupon on this order and write the order down to "
        "the captured amount."
    ),
    "FEE_RATE_MISMATCH": (
        "Raise this difference with Razorpay support, quoting the rate card rule "
        "and the payment date."
    ),
    "GST_ON_EXEMPT_CARD": (
        "Claim this GST back: the rate card exempts fees on domestic card "
        "payments of INR 2,000 or less."
    ),
    "UNMATCHED_BANK_CREDIT": (
        "Identify this credit. It may belong to another gateway, another "
        "account or a customer paying directly."
    ),
    "UNMATCHED_SETTLEMENT": (
        "Chase the transfer: Razorpay reports this settlement as paid but no "
        "bank credit matches it."
    ),
    "AMBIGUOUS": (
        "Two or more rows could fit. Pick the right one by hand: CloseProof "
        "will not guess."
    ),
    "UNEXPLAINED": (
        "Investigate by hand. CloseProof could not prove an explanation for "
        "this gap."
    ),
    "CERTIFICATE_REJECTED": (
        "A proposed match failed the verifier. Read the failed check before "
        "trusting any of these rows."
    ),
}


@dataclass
class Exception_:
    """One queue row. (`Exception_` so it cannot be raised by mistake.)"""

    exc_id: str
    status: str            # DIAGNOSED | UNEXPLAINED | AMBIGUOUS
    reason_code: str
    paise: int
    rows: list[str]
    explanation: str
    suggested_action: str
    cert_id: str | None = None
    link: str | None = None

    def to_record(self) -> dict:
        return {
            "exc_id": self.exc_id,
            "status": self.status,
            "reason_code": self.reason_code,
            "paise": self.paise,
            "rows": list(self.rows),
            "explanation": self.explanation,
            "suggested_action": self.suggested_action,
            "cert_id": self.cert_id,
            "link": self.link,
        }

    def to_json(self) -> dict:
        record = self.to_record()
        record["amount_inr"] = rupees(self.paise)
        return record


@dataclass
class ExceptionQueue:
    items: list[Exception_] = field(default_factory=list)

    def by_reason(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.reason_code] = counts.get(item.reason_code, 0) + 1
        return dict(sorted(counts.items()))

    def by_status(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.status] = counts.get(item.status, 0) + 1
        return dict(sorted(counts.items()))

    @property
    def unknowns(self) -> list[Exception_]:
        return [i for i in self.items if i.status in ("UNEXPLAINED", "AMBIGUOUS")]

    def total_paise(self) -> int:
        return sum(abs(i.paise) for i in self.items)

    def to_json(self) -> list[dict]:
        return [item.to_json() for item in self.items]


# Which leftovers phase 2 can name from keys alone.
LEFTOVER_CODES = {
    "order_amount_differs": ("CAPTURE_DIFFERS_FROM_ORDER", "DIAGNOSED"),
}


def build_exceptions(
    rejected: list[tuple[object, object]],
    fee_findings: list[tuple[str, object]],
    leftovers: list,
) -> ExceptionQueue:
    """Build the queue in a fixed order, so two runs agree."""
    queue = ExceptionQueue()
    counter = 0

    def add(**kwargs) -> None:
        nonlocal counter
        counter += 1
        code = kwargs["reason_code"]
        queue.items.append(
            Exception_(
                exc_id=f"EXC-{counter:04d}",
                suggested_action=ACTIONS.get(code, ACTIONS["UNEXPLAINED"]),
                **kwargs,
            )
        )

    # 1. anything the verifier turned down: the loudest case there is
    for proposal, verdict in rejected:
        add(
            status="UNEXPLAINED",
            reason_code="CERTIFICATE_REJECTED",
            paise=getattr(verdict, "target_paise", 0),
            rows=list(getattr(proposal, "fact_ids", [])),
            explanation=(
                f"{getattr(proposal, 'claim', '')}: the verifier refused it at check "
                f"{getattr(verdict, 'failed_check', '?')} - "
                f"{getattr(verdict, 'detail', '')}"
            ),
            cert_id=getattr(verdict, "cert_id", None),
            link=getattr(proposal, "link", None),
        )

    # 2. fees that do not follow the rate card
    for cert_id, finding in sorted(fee_findings, key=lambda f: f[1].fact_id):
        difference = finding.difference_paise
        direction = "more than" if difference > 0 else "less than"
        add(
            status="DIAGNOSED",
            reason_code=finding.reason_code,
            paise=abs(difference),
            rows=[finding.fact_id],
            explanation=(
                f"{finding.fact_id} was charged "
                f"{finding.charged_fee_paise + finding.charged_tax_paise} paise in "
                f"fee and GST, {direction} the "
                f"{finding.expected_fee_paise + finding.expected_tax_paise} paise "
                f"rule {finding.rule_id} asks for on that date"
                + (
                    f"; {finding.gst_exempt_by} exempts this payment from GST"
                    if finding.gst_exempt_by
                    else ""
                )
            ),
            cert_id=cert_id,
            link="fee_check",
        )

    # 3. everything the match engine could not close
    for left in sorted(leftovers, key=lambda l: (l.link, l.kind, l.rows[0])):
        code, status = LEFTOVER_CODES.get(
            left.kind, (left.reason_code, left.status)
        )
        add(
            status=status,
            reason_code=code,
            paise=abs(left.gap_paise),
            rows=list(left.rows) + list(left.candidates),
            explanation=left.note,
            link=left.link,
        )

    return queue
