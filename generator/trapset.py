"""The trap set: a fixed batch made of nothing but decoys.

It is kept separate from the planted batches so its score is visible on
its own. Every case here is one where a careless matcher - an amount and
date join, a fuzzy reference match, a solver with no uniqueness check, or
an LLM asked to "reconcile this" - will produce a confident wrong
answer.

Each decoy states what must happen:

  - `no_match`: nothing may be matched here. The right answer is to say
    so and send it to a person.
  - `exact_match_only`: there *is* a right answer, and only it may be
    accepted. A decoy that cannot be solved at all would not prove that
    refusing is better than guessing.

The batch is hand-built rather than planted, so the cases are exactly
the ones we mean to test, and the same every time.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from . import GENERATOR_VERSION, source_fingerprint
from .config import GenConfig
from .context import GenContext
from .models import BankLine, Order, Payment, ReconRow, Settlement
from .writers import write_all

START = date(2026, 10, 5)          # a Monday
SEED = 777


class TrapSetBuilder:
    """Builds the files row by row. Every amount is stated, not drawn."""

    def __init__(self, out_dir: str | Path) -> None:
        self.cfg = GenConfig(
            seed=SEED,
            n_orders=1,   # nothing here is drawn at random
            days=20,
            start_date=START,
            difficulty="hard",
            chaos_rate=0.0,
            ensure_all_codes=False,
            n_traps=0,
            loose_rate=0.0,
            bank_noise=False,
            out_dir=Path(out_dir),
            tags=["trapset"],
        )
        self.ctx = GenContext.build(self.cfg)
        self.decoys: list[dict] = []
        self._bank: list[BankLine] = []
        # Each decoy gets its own week. Tier 3 looks for candidates within
        # seven days of a credit, so this keeps every case self-contained:
        # a failure is then the matcher's, not the batch's.
        self.days = [self.ctx.cal.add_working_days(START, 7 * i) for i in range(8)]

    # ------------------------------------------------------------- helpers

    def payment(self, amount: int, on: date, settled: date) -> Payment:
        """A clean UPI payment: in October the rate card charges no fee, so
        the net is the amount and every sum below is readable."""
        order = Order(
            order_id=self.ctx.ids.order(),
            receipt=self.ctx.ids.receipt(on.year),
            created_at=datetime.combine(on, datetime.min.time()).replace(hour=10),
            amount_paise=amount,
        )
        self.ctx.orders[order.order_id] = order
        payment = Payment(
            payment_id=self.ctx.ids.payment(),
            order_id=order.order_id,
            amount_paise=amount,
            method="upi",
            card_type=None,
            card_network=None,
            international=False,
            captured_at=order.created_at.replace(hour=11),
        )
        payment.fee_paise = payment.tax_paise = 0
        payment.expected_fee_paise = payment.expected_tax_paise = 0
        self.ctx.payments[payment.payment_id] = payment
        return payment

    def settlement(self, settled: date, utr: str) -> Settlement:
        settlement = Settlement(
            settlement_id=self.ctx.ids.settlement(),
            batch_date=settled - timedelta(days=2),
            settled_at=settled,
            utr=utr,
        )
        self.ctx.settlements[settlement.settlement_id] = settlement
        return settlement

    def payment_row(
        self, payment: Payment, settlement: Settlement | None, settled: date,
        loose: bool = False,
    ) -> ReconRow:
        if settlement is not None:
            settlement.payment_ids.append(payment.payment_id)
            payment.ledger_settlement_id = settlement.settlement_id
        row = ReconRow(
            entity_id=payment.payment_id,
            type="payment",
            debit=0,
            credit=payment.net_paise,
            amount=payment.amount_paise,
            fee=payment.fee_paise,
            tax=payment.tax_paise,
            on_hold=0,
            settled_at=settled,
            settlement_id="" if loose else settlement.settlement_id,
            settlement_utr="" if loose else settlement.utr,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )
        self.ctx.recon.append(row)
        return row

    def refund_row(
        self, payment: Payment, amount: int, settled: date, loose: bool = False,
        settlement: Settlement | None = None,
    ) -> ReconRow:
        row = ReconRow(
            entity_id=self.ctx.ids.refund(),
            type="refund",
            debit=amount,
            credit=0,
            amount=amount,
            fee=0,
            tax=0,
            on_hold=0,
            settled_at=settled,
            settlement_id="" if loose else settlement.settlement_id,
            settlement_utr="" if loose else settlement.utr,
            payment_id=payment.payment_id,
            order_id=payment.order_id,
        )
        self.ctx.recon.append(row)
        return row

    def credit(self, amount: int, on: date, narration: str, ref: str = "") -> BankLine:
        line = BankLine(
            txn_date=on,
            value_date=on,
            narration=narration,
            ref_no=ref,
            credit_paise=amount,
            debit_paise=0,
        )
        self._bank.append(line)
        return line

    def decoy(self, kind: str, expect: str, note: str, **extra) -> dict:
        record = {
            "id": f"TRAP-{len(self.decoys) + 1:02d}",
            "kind": kind,
            "expect": expect,
            "note": note,
            **extra,
        }
        self.decoys.append(record)
        return record

    # --------------------------------------------------------------- build

    def build(self) -> dict:
        self._subset_two_ways()
        self._twin_settlement_nets()
        self._one_paisa_apart()
        self._colliding_utrs_same_amount()
        self._decoy_credit_of_the_same_amount()
        self._two_razorpay_credits_same_amount()
        self._subset_that_needs_a_refund()
        return self._finish()

    # TRAP-01: two different groups of loose rows add up to the credit.
    def _subset_two_ways(self) -> None:
        day = self.days[0]
        amounts = [100000, 200000, 300000]
        rows = []
        for amount in amounts:
            payment = self.payment(amount, day - timedelta(days=2), day)
            rows.append(self.payment_row(payment, None, day, loose=True))
        line = self.credit(
            300000, day, "NEFT CR-RAZORPAY SOFTWARE PRIVATE LIMITED", ""
        )
        line.settlement_id = None
        self.decoy(
            "SUBSET_TWO_WAYS",
            "no_match",
            "INR 3,000 could be the one 3,000 line or the 1,000 and 2,000 "
            "lines together. A solver without a uniqueness check picks one.",
            rows=[f"recon:{r.entity_id}" for r in rows],
            credits=[line],
        )

    # TRAP-02: two settlements with identical nets and unreadable bank text.
    def _twin_settlement_nets(self) -> None:
        day = self.days[1]
        pairs = []
        for _ in range(2):
            settlement = self.settlement(day, self._utr(day))
            payment = self.payment(555500, day - timedelta(days=2), day)
            self.payment_row(payment, settlement, day)
            line = self.credit(555500, day, "NEFT CR-RAZORPAY SOFTW")
            line.settlement_id = None       # the files do not say which is which
            pairs.append((settlement, line))
        self.decoy(
            "TWIN_SETTLEMENT_NET",
            "no_match",
            "Two settlements of INR 5,555 on the same day, and two credits of "
            "INR 5,555, with the UTR cut out of both descriptions. Either "
            "pairing balances, so neither may be accepted.",
            rows=[f"settlement:{s.settlement_id}" for s, _ in pairs],
            credits=[line for _, line in pairs],
        )

    # TRAP-03: two settlements one paisa apart. Exact maths tells them apart.
    def _one_paisa_apart(self) -> None:
        day = self.days[2]
        correct = {}
        for amount in (777700, 777701):
            settlement = self.settlement(day, self._utr(day))
            payment = self.payment(amount, day - timedelta(days=2), day)
            self.payment_row(payment, settlement, day)
            line = self.credit(amount, day, "IMPS/RAZORPAYSOFT/SETTLEMENT")
            line.settlement_id = None
            correct[amount] = (settlement.settlement_id, line)
        self.decoy(
            "ONE_PAISA_APART",
            "exact_match_only",
            "Two credits one paisa apart, with no readable UTR. Any tolerance "
            "merges them; exact paise tells them apart, so both must be "
            "matched, each to its own.",
            rows=[sid for sid, _ in correct.values()],
            credits=[line for _, line in correct.values()],
            pairs=[
                {"settlement_id": sid, "credit_paise": amount}
                for amount, (sid, _line) in correct.items()
            ],
        )

    # TRAP-04: UTRs that differ only at the end, both descriptions truncated.
    def _colliding_utrs_same_amount(self) -> None:
        day = self.days[3]
        stem = "UTIBR261012999"
        lines = []
        settlements = []
        for tail in ("11", "12"):
            settlement = self.settlement(day, f"{stem}{tail}")
            payment = self.payment(246800, day - timedelta(days=2), day)
            self.payment_row(payment, settlement, day)
            settlements.append(settlement)
            line = self.credit(246800, day, f"NEFT-{stem}")   # cut short
            line.settlement_id = None
            lines.append(line)
        self.decoy(
            "UTR_PREFIX_COLLISION",
            "no_match",
            "Two UTRs differing only in their last two characters, both "
            "descriptions cut off before them, and both credits the same "
            "amount. A fuzzy reference match links the wrong one.",
            rows=[f"settlement:{s.settlement_id}" for s in settlements],
            credits=lines,
        )

    # TRAP-05: a credit from somewhere else, for exactly the settled amount.
    def _decoy_credit_of_the_same_amount(self) -> None:
        day = self.days[4]
        settlement = self.settlement(day, self._utr(day))
        payment = self.payment(135700, day - timedelta(days=2), day)
        self.payment_row(payment, settlement, day)
        real = self.credit(135700, day, "ACH C- RAZORPAY SOFTWARE PRIV")
        other = self.credit(135700, day, "NEFT CR-ACME DISTRIBUTORS WHOLESALE")
        real.settlement_id = None
        other.settlement_id = None
        self.decoy(
            "DECOY_CREDIT_SAME_AMOUNT",
            "exact_match_only",
            "A customer paid the shop INR 1,357 directly on the same day a "
            "settlement of INR 1,357 landed, and the settlement's UTR is not "
            "in the text. Amount and date alone cannot tell them apart, but "
            "one description names Razorpay and the other does not, so there "
            "is a right answer and only it may be accepted.",
            rows=[f"settlement:{settlement.settlement_id}"],
            credits=[real, other],
            pairs=[
                {
                    "settlement_id": settlement.settlement_id,
                    "credit_paise": 135700,
                }
            ],
        )

    # TRAP-06: the same trick, with the one signal that solved it removed.
    def _two_razorpay_credits_same_amount(self) -> None:
        day = self.days[5]
        settlement = self.settlement(day, self._utr(day))
        payment = self.payment(246913, day - timedelta(days=2), day)
        self.payment_row(payment, settlement, day)
        mine = self.credit(246913, day, "NEFT CR-RAZORPAY SOFTWARE PVT LTD")
        theirs = self.credit(
            246913, day, "NEFT CR-RAZORPAY SOFTWARE PVT LTD-OTHER ACCOUNT"
        )
        mine.settlement_id = None
        theirs.settlement_id = None
        self.decoy(
            "TWO_RAZORPAY_CREDITS",
            "no_match",
            "Two credits of INR 2,469.13 on the same day, both from Razorpay, "
            "neither carrying a readable UTR: one is this settlement and one "
            "is a payout to another account of the same merchant. Nothing in "
            "the files tells them apart, so neither may be accepted.",
            rows=[f"settlement:{settlement.settlement_id}"],
            credits=[mine, theirs],
        )

    # TRAP-06: loose rows where the only group that fits includes a refund.
    def _subset_that_needs_a_refund(self) -> None:
        day = self.days[6]
        first = self.payment(500000, day - timedelta(days=2), day)
        second = self.payment(300000, day - timedelta(days=2), day)
        decoy_payment = self.payment(900000, day - timedelta(days=2), day)
        rows = [
            self.payment_row(first, None, day, loose=True),
            self.payment_row(second, None, day, loose=True),
            self.refund_row(first, 100000, day, loose=True),
            self.payment_row(decoy_payment, None, day, loose=True),
        ]
        line = self.credit(700000, day, "RTGS CR RAZORPAY SOFTWARE PVT LTD")
        line.settlement_id = None
        self.decoy(
            "SUBSET_WITH_REFUND",
            "exact_match_only",
            "INR 7,000 is 5,000 plus 3,000 minus a 1,000 refund, and nothing "
            "else fits. A solver that ignores refunds finds nothing; one that "
            "guesses picks the 9,000 line and calls it close.",
            rows=[f"recon:{r.entity_id}" for r in rows[:3]],
            credits=[line],
            members=[f"recon:{r.entity_id}" for r in rows[:3]],
        )

    def _utr(self, day: date) -> str:
        return f"HDFCN{day.strftime('%y%m%d')}{self.ctx.rng.randrange(10**7):07d}"

    # -------------------------------------------------------------- finish

    def _finish(self) -> dict:
        self._bank.sort(key=lambda b: (b.txn_date, b.credit_paise, b.narration))
        for line in self._bank:
            line.line_id = self.ctx.ids.bank_line()
        self.ctx.bank = self._bank

        line_of: dict[int, str] = {id(line): line.line_id for line in self._bank}
        decoys = []
        for decoy in self.decoys:
            record = dict(decoy)
            record["credits"] = [
                f"bank:{line_of[id(line)]}" for line in decoy.get("credits", [])
            ]
            if "pairs" in record:
                # Resolve each pair against this decoy's own credits: two
                # decoys may use the same amount.
                mine = decoy.get("credits", [])
                record["pairs"] = [
                    {
                        "settlement_id": pair["settlement_id"],
                        "credit": f"bank:{_line_for(mine, pair['credit_paise'])}",
                    }
                    for pair in record["pairs"]
                ]
            decoys.append(record)

        key = {
            "generator": {
                "name": "closeproof-trapset",
                "version": GENERATOR_VERSION,
                "fingerprint": source_fingerprint(),
            },
            "seed": SEED,
            "config": self.cfg.to_json(),
            "kind": "trapset",
            "decoys": decoys,
            "totals": {
                "orders": len(self.ctx.orders),
                "payments": len(self.ctx.payments),
                "recon_rows": len(self.ctx.recon),
                "bank_lines": len(self.ctx.bank),
                "decoys": len(decoys),
            },
            "bank_credits": {},
            "settlements_without_credit": {},
            "orphans": [],
            "duplicate_orders": [],
            "non_razorpay_bank_lines": [],
            "traps": [],
            "trap_details": [],
            "planted_counts": {},
            "unplanted_codes": [],
            "loose_bank_credits": {},
            "notes": [
                "every case in this batch is a decoy; see decoys[] for what "
                "must happen to each"
            ],
        }
        write_all(self.ctx, key)
        return key


def _line_for(lines: list[BankLine], paise: int) -> str:
    """The credit of this amount that names Razorpay, if the decoy has two."""
    options = [line for line in lines if line.credit_paise == paise]
    named = [line for line in options if "RAZORPAY" in line.narration.upper()]
    return (named or options)[0].line_id


def build(out_dir: str | Path = "data/trapset") -> dict:
    return TrapSetBuilder(out_dir).build()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python -m generator.trapset")
    parser.add_argument("--out", default="data/trapset")
    args = parser.parse_args(argv)
    key = build(args.out)
    print(f"trap set written to {args.out}: {key['totals']['decoys']} decoys")
    for decoy in key["decoys"]:
        print(f"  {decoy['id']}  {decoy['kind']:<26} must {decoy['expect']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
