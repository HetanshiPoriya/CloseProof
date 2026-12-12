"""Step 4: write the bank statement.

One credit per settlement, dated when Razorpay paid it, described the way
a bank describes it: short, inconsistent and sometimes cut off.
"""

from __future__ import annotations

from datetime import timedelta

from .context import GenContext
from .models import BankLine

NARRATION_TEMPLATES = (
    "NEFT-{utr}-RAZORPAY SOFTWARE PRIVATE LIMITED",
    "IMPS/{utr}/RAZORPAYSOFT/SETTLEMENT",
    "NEFT CR-UTIB0000001-RAZORPAY SOFTWARE PVT LTD-{utr}",
    "RTGS CR {utr} RAZORPAY SOFTWARE PVT LTD",
    "ACH C- RAZORPAY SOFTWARE PRIV-{utr}",
)

NOISE_DEBITS = (
    "NEFT DR-{ref}-SHIPROCKET LOGISTICS",
    "ACH D- GSTN PAYMENT {ref}",
    "SALARY PAYOUT {ref}",
    "NEFT DR-{ref}-META PLATFORMS ADS",
    "UPI/DR/{ref}/OFFICE RENT",
)

NOISE_CREDITS = (
    "NEFT CR-{ref}-ACME DISTRIBUTORS WHOLESALE",
    "INT CR-SAVINGS INTEREST {ref}",
)


# A squashed description still contains the UTR, so a reader that takes
# the punctuation out gets it back and there is nothing to report. The
# other three styles take it out of the text as written.
GARBLE_STYLES = ("truncate", "drop_utr", "squash", "split_utr")
GARBLE_STYLES_THAT_HIDE_THE_UTR = ("truncate", "drop_utr", "split_utr")


def _garble(ctx: GenContext, narration: str, utr: str) -> str:
    """Cut the text short or reformat it, the way bank feeds do."""
    styles = (
        GARBLE_STYLES_THAT_HIDE_THE_UTR
        if ctx.cfg.ensure_all_codes
        else GARBLE_STYLES
    )
    style = ctx.rng.choice(list(styles))
    if style == "truncate":
        return narration[: ctx.rng.randrange(18, 30)]
    if style == "drop_utr":
        return narration.replace(utr, "").replace("--", "-").strip(" -")
    if style == "squash":
        return narration.replace("-", "").replace("/", "").replace(" ", "")[:34]
    half = len(utr) // 2
    return narration.replace(utr, f"{utr[:half]} {utr[half:]}")


def build(ctx: GenContext) -> None:
    # Chaos may have moved a settlement's date; keep every recon row in step.
    for row in ctx.recon:
        settlement = ctx.settlements.get(row.settlement_id)
        if settlement is not None:
            row.settled_at = settlement.settled_at

    lines: list[BankLine] = []
    for settlement in ctx.settlement_list():
        sid = settlement.settlement_id
        tweak = ctx.tweak(sid)
        credit = ctx.credit_paise(sid) + tweak.rounding_paise
        if credit <= 0:
            ctx.notes.append(
                f"{sid} nets {credit} paise, so Razorpay sends no transfer for it"
            )
            continue
        narration = ctx.rng.choice(NARRATION_TEMPLATES).format(utr=settlement.utr)
        ref_no = settlement.utr
        if tweak.garble:
            narration = _garble(ctx, narration, settlement.utr)
            # Half the time the reference column loses the UTR too. When it
            # does not, the line still links perfectly and the answer key
            # does not count the garbling as a problem - which is exactly
            # the case that catches a system that invents one. A batch
            # asked to show every code keeps the reference blank, so the
            # code it is there to demonstrate is really there.
            if ctx.cfg.ensure_all_codes or ctx.rng.random() < 0.5:
                ref_no = ""
        line = BankLine(
            txn_date=settlement.settled_at,
            value_date=settlement.settled_at,
            narration=narration,
            ref_no=ref_no,
            credit_paise=credit,
            debit_paise=0,
            settlement_id=sid,
        )
        lines.append(line)

    if ctx.cfg.bank_noise:
        lines.extend(_noise(ctx))

    lines.sort(key=lambda b: (b.txn_date, b.settlement_id or "zzz", b.narration))
    for line in lines:
        line.line_id = ctx.ids.bank_line()
        if line.settlement_id:
            ctx.settlements[line.settlement_id].bank_line_id = line.line_id
    ctx.bank = lines


def _noise(ctx: GenContext) -> list[BankLine]:
    """The shop's other bank activity, which has nothing to do with Razorpay."""
    cfg = ctx.cfg
    out: list[BankLine] = []
    for day_offset in range(0, cfg.days, 2):
        day = cfg.start_date + timedelta(days=day_offset + cfg.settlement_lag_days)
        if not ctx.cal.is_working_day(day):
            continue
        ref = f"{ctx.rng.randrange(10**9, 10**10)}"
        if ctx.rng.random() < 0.85:
            out.append(
                BankLine(
                    txn_date=day,
                    value_date=day,
                    narration=ctx.rng.choice(NOISE_DEBITS).format(ref=ref),
                    ref_no=ref,
                    credit_paise=0,
                    debit_paise=ctx.rng.randrange(500, 90000) * 100,
                )
            )
        else:
            out.append(
                BankLine(
                    txn_date=day,
                    value_date=day,
                    narration=ctx.rng.choice(NOISE_CREDITS).format(ref=ref),
                    ref_no=ref,
                    credit_paise=ctx.rng.randrange(500, 40000) * 100,
                    debit_paise=0,
                )
            )
    return out
