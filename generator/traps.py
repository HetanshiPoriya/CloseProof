"""Step 3: plant traps.

A trap is data that tempts a lazy matcher into a wrong match: two
payments of the same amount, two settlements whose credits are identical
or one paisa apart, two bank references that share a long prefix. None of
them changes how much money is owed, so they add no gap: a trap is only
ever a chance to be wrong.

The trap score is reported on its own, because this is where an
amount-and-date matcher, or an LLM asked to "reconcile", quietly invents
a link.
"""

from __future__ import annotations

from .clean import price, refresh_payment_row
from .context import GenContext
from .models import Payment, Settlement, Trap

TRAP_KINDS = (
    "TWIN_PAYMENT_AMOUNT",
    "TWIN_SETTLEMENT_NET",
    "ONE_PAISA_APART",
    "UTR_PREFIX_COLLISION",
)

MIN_AMOUNT_PAISE = 10000
MAX_AMOUNT_PAISE = 50_000_000
CLAIM = "trap_row"


def net_for(ctx: GenContext, payment: Payment, amount_paise: int) -> int:
    quote = ctx.rate_card.quote(
        method=payment.method,
        amount_paise=amount_paise,
        on=payment.captured_at.date(),
        card_type=payment.card_type,
        international=payment.international,
    )
    return amount_paise - quote.fee_paise - quote.tax_paise


def solve_amount_for_net(ctx: GenContext, payment: Payment, target_net: int) -> int | None:
    """The gross amount whose net is exactly `target_net`, or None.

    net() is non-decreasing in the amount, so a binary search finds it or
    proves there is no exact answer.
    """
    lo, hi = MIN_AMOUNT_PAISE, MAX_AMOUNT_PAISE
    while lo <= hi:
        mid = (lo + hi) // 2
        net = net_for(ctx, payment, mid)
        if net < target_net:
            lo = mid + 1
        elif net > target_net:
            hi = mid - 1
        else:
            return mid
    return None


def _free_payments(ctx: GenContext, settlement: Settlement) -> list[Payment]:
    return [
        ctx.payments[pid]
        for pid in settlement.payment_ids
        if pid in ctx.payments
        and ctx.payments[pid].order_id
        and not ctx.is_claimed("row_touched", pid)
        and not ctx.is_claimed(CLAIM, pid)
    ]


def _retarget(ctx: GenContext, payment: Payment, new_amount: int) -> None:
    """Move a payment and its order to a new amount, repriced from the card."""
    order = ctx.orders[payment.order_id]
    payment.amount_paise = new_amount
    order.amount_paise = new_amount
    price(ctx, payment)
    refresh_payment_row(ctx, payment)
    ctx.claim(CLAIM, payment.payment_id)
    ctx.claim("row_touched", payment.payment_id)


def plant_all(ctx: GenContext) -> None:
    if ctx.cfg.n_traps <= 0:
        return
    planters = {
        "TWIN_PAYMENT_AMOUNT": _twin_payment_amount,
        "TWIN_SETTLEMENT_NET": lambda c: _equalise_nets(c, offset=0),
        "ONE_PAISA_APART": lambda c: _equalise_nets(c, offset=1),
        "UTR_PREFIX_COLLISION": _utr_prefix_collision,
    }
    for i in range(ctx.cfg.n_traps):
        kind = TRAP_KINDS[i % len(TRAP_KINDS)]
        planters[kind](ctx)


def _pairs_settling_together(ctx: GenContext) -> list[tuple[Settlement, Settlement]]:
    out = []
    settlements = ctx.settlement_list()
    for i, a in enumerate(settlements):
        for b in settlements[i + 1 :]:
            if a.settled_at == b.settled_at:
                out.append((a, b))
    return out


def _twin_payment_amount(ctx: GenContext) -> None:
    """Two payments of exactly the same amount, settled on the same date, in
    different settlements."""
    for a, b in _pairs_settling_together(ctx):
        left, right = _free_payments(ctx, a), _free_payments(ctx, b)
        if not left or not right:
            continue
        source = ctx.rng.choice(left)
        target = ctx.rng.choice(right)
        _retarget(ctx, target, source.amount_paise)
        ctx.record_trap(
            Trap(
                kind="TWIN_PAYMENT_AMOUNT",
                rows=[source.payment_id, target.payment_id],
                note=(
                    f"{source.payment_id} ({a.settlement_id}) and "
                    f"{target.payment_id} ({b.settlement_id}) are both "
                    f"{source.amount_paise} paise and both settle on "
                    f"{a.settled_at.isoformat()}"
                ),
            )
        )
        return


def _equalise_nets(ctx: GenContext, offset: int) -> None:
    """Make one settlement's credit equal another's, or `offset` paise away.

    Settlements carrying a planted 1-paisa rounding difference are left
    out: the bank credit there is not the recon net, so the trap would
    not be the trap it claims to be.
    """
    settlements = [
        s
        for s in ctx.settlement_list()
        if _free_payments(ctx, s) and ctx.tweak(s.settlement_id).rounding_paise == 0
    ]
    ctx.rng.shuffle(settlements)
    for a in settlements:
        for b in settlements:
            if b.settlement_id == a.settlement_id or b.settled_at == a.settled_at:
                continue
            target_credit = ctx.credit_paise(a.settlement_id) + offset
            delta = target_credit - ctx.credit_paise(b.settlement_id)
            if delta == 0:
                continue
            for payment in _free_payments(ctx, b):
                want_net = net_for(ctx, payment, payment.amount_paise) + delta
                if want_net < MIN_AMOUNT_PAISE:
                    continue
                amount = solve_amount_for_net(ctx, payment, want_net)
                if amount is None:
                    continue
                _retarget(ctx, payment, amount)
                kind = "TWIN_SETTLEMENT_NET" if offset == 0 else "ONE_PAISA_APART"
                ctx.record_trap(
                    Trap(
                        kind=kind,
                        rows=[a.settlement_id, b.settlement_id, payment.payment_id],
                        note=(
                            f"{b.settlement_id} now nets "
                            f"{ctx.credit_paise(b.settlement_id)} paise against "
                            f"{a.settlement_id}'s "
                            f"{ctx.credit_paise(a.settlement_id)} paise, settled "
                            f"{a.settled_at.isoformat()} and "
                            f"{b.settled_at.isoformat()}"
                        ),
                    )
                )
                return


def _utr_prefix_collision(ctx: GenContext) -> None:
    """Two UTRs that share a long prefix, so a sloppy regex links the wrong
    settlement."""
    settlements = [s for s in ctx.settlement_list() if len(s.utr) >= 8]
    if len(settlements) < 2:
        return
    taken = ctx.flags.setdefault("utr_trap", set())
    for a in settlements:
        if a.settlement_id in taken:
            continue
        for b in settlements:
            if b.settlement_id in (a.settlement_id, *taken):
                continue
            if len(b.utr) != len(a.utr):
                continue
            tail = "".join(
                "1" if ch != "1" else "2" for ch in a.utr[-2:]
            )
            new_utr = a.utr[:-2] + tail
            if new_utr == a.utr:
                continue
            b.utr = new_utr
            for row in ctx.recon:
                if row.settlement_id == b.settlement_id:
                    row.settlement_utr = new_utr
            taken.update({a.settlement_id, b.settlement_id})
            ctx.record_trap(
                Trap(
                    kind="UTR_PREFIX_COLLISION",
                    rows=[a.settlement_id, b.settlement_id],
                    note=(
                        f"{a.settlement_id} has UTR {a.utr} and "
                        f"{b.settlement_id} has UTR {b.utr}: they differ only in "
                        "the last two characters"
                    ),
                )
            )
            return
