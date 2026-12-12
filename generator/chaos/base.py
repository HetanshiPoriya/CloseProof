"""What a chaos type is.

One file per reason code. Each one says whether it can be planted in a
settlement, and plants it, returning the answer-key records.

`delta_paise` on an injection is its effect on

    bank credit - what the shop's books expect

so that for every bank credit:

    ledger expected + baseline fee/GST + sum(delta_paise) == credit

The generator asserts that identity before writing anything. `paise` is
a different number: the headline figure the gap detective must name, for
example the fee kept on a refund rather than the refund itself.
"""

from __future__ import annotations

from datetime import date, timedelta

from ..context import GenContext
from ..models import Injection, Payment, ReconRow, Settlement

CLAIM_ROW = "row_touched"      # a payment whose money was changed
CLAIM_REFUND = "refunded"      # a payment already refunded
CLAIM_SETTLEMENT = "settlement_touched"


class Chaos:
    """Base class. Subclasses set `code` and implement `plant`."""

    code: str = ""
    needs_members: int = 1

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return len(self.free_payments(ctx, settlement)) >= self.needs_members

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        raise NotImplementedError

    # ----------------------------------------------------------- utilities

    def free_payments(
        self, ctx: GenContext, settlement: Settlement, claim: str = CLAIM_ROW
    ) -> list[Payment]:
        return [
            ctx.payments[pid]
            for pid in settlement.payment_ids
            if pid in ctx.payments
            and not ctx.is_claimed(claim, pid)
            and not ctx.is_claimed(CLAIM_REFUND, pid)
            and ctx.payments[pid].order_id
        ]

    def pick_payment(
        self, ctx: GenContext, settlement: Settlement, claim: str = CLAIM_ROW
    ) -> Payment | None:
        options = self.free_payments(ctx, settlement, claim)
        if not options:
            return None
        payment = ctx.rng.choice(options)
        ctx.claim(claim, payment.payment_id)
        if claim != CLAIM_ROW:
            ctx.claim(CLAIM_ROW, payment.payment_id)
        return payment

    def earlier_settlements(
        self, ctx: GenContext, settlement: Settlement, min_gap_days: int = 1
    ) -> list[Settlement]:
        return [
            s
            for s in ctx.settlement_list()
            if s.batch_date <= settlement.batch_date - timedelta(days=min_gap_days)
        ]

    def later_settlements(
        self, ctx: GenContext, settlement: Settlement
    ) -> list[Settlement]:
        return [
            s
            for s in ctx.settlement_list()
            if s.settled_at > settlement.settled_at
        ]

    def new_row(
        self,
        ctx: GenContext,
        settlement: Settlement,
        *,
        entity_id: str,
        type: str,
        debit: int = 0,
        credit: int = 0,
        amount: int = 0,
        fee: int = 0,
        tax: int = 0,
        payment_id: str | None = None,
        order_id: str | None = None,
        dispute_id: str | None = None,
        settled_at: date | None = None,
    ) -> ReconRow:
        return ctx.add_recon_row(
            ReconRow(
                entity_id=entity_id,
                type=type,
                debit=debit,
                credit=credit,
                amount=amount or (debit or credit),
                fee=fee,
                tax=tax,
                on_hold=0,
                settled_at=settled_at or settlement.settled_at,
                settlement_id=settlement.settlement_id,
                settlement_utr=settlement.utr,
                payment_id=payment_id,
                order_id=order_id,
                dispute_id=dispute_id,
            )
        )
