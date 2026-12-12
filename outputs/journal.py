"""Draft journal entries.

For each certified settlement, the entry an accountant would post.
CloseProof drafts it and never posts it. Debits must equal credits to the
paisa, or the draft is not produced at all.

The GST line matters: Razorpay's consolidated fee invoice lets the
merchant claim input tax credit, so the GST on fees is not an expense.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.money import rupees

BANK = "Bank"
FEES = "Payment gateway fees"
GST = "GST input tax credit"
CLEARING = "Razorpay clearing (payments minus refunds)"
ROUNDING = "Rounding differences"


class JournalError(AssertionError):
    pass


@dataclass
class Line:
    account: str
    debit_paise: int = 0
    credit_paise: int = 0

    def to_json(self) -> dict:
        return {
            "account": self.account,
            "debit_paise": self.debit_paise,
            "credit_paise": self.credit_paise,
            "debit_inr": rupees(self.debit_paise) if self.debit_paise else "",
            "credit_inr": rupees(self.credit_paise) if self.credit_paise else "",
        }


@dataclass
class JournalEntry:
    entry_id: str
    on: str
    narrative: str
    cert_id: str
    lines: list[Line] = field(default_factory=list)

    @property
    def debits(self) -> int:
        return sum(line.debit_paise for line in self.lines)

    @property
    def credits(self) -> int:
        return sum(line.credit_paise for line in self.lines)

    def check(self) -> None:
        if self.debits != self.credits:
            raise JournalError(
                f"{self.entry_id} does not balance: debits {self.debits} paise, "
                f"credits {self.credits} paise"
            )

    def to_json(self) -> dict:
        return {
            "entry_id": self.entry_id,
            "date": self.on,
            "narrative": self.narrative,
            "cert_id": self.cert_id,
            "lines": [line.to_json() for line in self.lines],
            "total_paise": self.debits,
        }


def draft_entries(
    store, accepted: list, strict: bool = True, dropped: list | None = None
) -> list[JournalEntry]:
    """One entry per certified settlement to bank credit match.

    `strict` is how it should always run: an entry that does not balance
    is a bug and stops the run. The phase 5 baseline that switches the
    verifier off runs with `strict=False`, because without the gate the
    matches it drafts from really do not balance - which is the finding,
    and it belongs in the report rather than in a traceback.
    """
    entries: list[JournalEntry] = []
    facts = {f.fact_id: f for f in store.facts()}

    for number, proposal in enumerate(
        [p for p in accepted if p.link == "settlement->bank_credit"], start=1
    ):
        credit = facts[proposal.target_fact]
        rows = [facts[t.fact_id] for t in proposal.terms]
        seen: dict[str, object] = {}
        for row in rows:
            seen.setdefault(row.fact_id, row)
        rows = list(seen.values())

        fee = sum(r.field("fee") or 0 for r in rows if r.kind == "recon_payment")
        tax = sum(r.field("tax") or 0 for r in rows if r.kind == "recon_payment")
        gross = sum(r.field("amount") or 0 for r in rows if r.kind == "recon_payment")
        refunds = sum(
            r.field("amount") or 0
            for r in rows
            if r.kind in ("recon_refund", "recon_transfer")
        )
        adjustments = sum(
            (r.field("credit") or 0) - (r.field("debit") or 0)
            for r in rows
            if r.kind == "recon_adjustment"
        )
        clearing = gross - refunds + adjustments

        lines = [Line(BANK, debit_paise=credit.field("credit"))]
        if fee:
            lines.append(Line(FEES, debit_paise=fee))
        if tax:
            lines.append(Line(GST, debit_paise=tax))
        if clearing >= 0:
            lines.append(Line(CLEARING, credit_paise=clearing))
        else:
            lines.append(Line(CLEARING, debit_paise=-clearing))

        # A certified paisa of rounding gets its own line, never a
        # silent tolerance. It is the only residual a certificate may
        # carry, and the verifier has already checked the claim.
        residual = int(getattr(proposal, "residual_paise", 0) or 0)
        if residual > 0:
            lines.append(Line(ROUNDING, credit_paise=residual))
        elif residual < 0:
            lines.append(Line(ROUNDING, debit_paise=-residual))

        entry = JournalEntry(
            entry_id=f"JE-{number:04d}",
            on=str(credit.key("txn_date") or ""),
            narrative=proposal.claim,
            cert_id=proposal.cert_id,
            lines=lines,
        )
        try:
            entry.check()
        except JournalError:
            if strict:
                raise
            if dropped is not None:
                dropped.append(entry.to_json())
            continue
        entries.append(entry)
    return entries
