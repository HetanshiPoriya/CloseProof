"""Step 1: make clean data.

Orders are created over the window, paid, priced from the rate card and
grouped into one settlement per sales day, paid T+2 working days later.
Nothing is wrong yet: at the end of this step every bank credit equals
the shop's expectation minus fee and GST, to the paisa.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .context import GenContext
from .models import Order, Payment, ReconRow, Settlement

# Amount bands for a D2C shop, in paise, with weights.
AMOUNT_BANDS = (
    ((19900, 99900), 30),
    ((99900, 499900), 40),
    ((499900, 1999900), 20),
    ((1999900, 9999900), 8),
    ((9999900, 24999900), 2),
)

CARD_TYPES = (("debit", 55), ("credit", 40), ("prepaid", 5))
CARD_NETWORKS = (("Visa", 40), ("Mastercard", 32), ("RuPay", 24), ("Amex", 4))
WEEKDAY_WEIGHTS = (10, 10, 11, 12, 14, 13, 12)  # Mon..Sun, D2C sells at weekends

UTR_SHAPES = ("utib", "numeric16", "citi", "hdfc")


def _weighted(ctx: GenContext, pairs) -> object:
    values = [v for v, _ in pairs]
    weights = [w for _, w in pairs]
    return ctx.rng.choices(values, weights=weights, k=1)[0]


def _amount_paise(ctx: GenContext) -> int:
    lo, hi = _weighted(ctx, AMOUNT_BANDS)
    base = ctx.rng.randrange(lo // 100, hi // 100) * 100
    tail = ctx.rng.choices([0, 50, 99], weights=[60, 10, 30], k=1)[0]
    return base + tail


def _method(ctx: GenContext) -> tuple[str, str | None, str | None, bool]:
    from .config import METHOD_MIX

    method = _weighted(ctx, METHOD_MIX)
    if method != "card":
        return method, None, None, False
    card_type = _weighted(ctx, CARD_TYPES)
    network = _weighted(ctx, CARD_NETWORKS)
    international = ctx.rng.random() < 0.04
    if international:
        card_type = "credit"
    return method, card_type, network, international


def _captured_at(ctx: GenContext, day: date) -> datetime:
    hour = ctx.rng.choices(
        range(24),
        weights=[1, 1, 1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 8, 7, 7, 7, 8, 9, 10, 11, 10, 7, 4, 2],
        k=1,
    )[0]
    return datetime(day.year, day.month, day.day, hour, ctx.rng.randrange(60), ctx.rng.randrange(60))


def make_utr(ctx: GenContext, settled_at: date, shape: str | None = None) -> str:
    """A bank reference number. The shape varies on purpose: the Razorpay
    docs warn not to rely on the UTR's format."""
    shape = shape or ctx.rng.choice(UTR_SHAPES)
    stamp = settled_at.strftime("%y%m%d")
    if shape == "utib":
        return f"UTIBR{stamp}{ctx.rng.randrange(10**6):06d}"
    if shape == "numeric16":
        return f"{ctx.rng.randrange(10**15, 10**16)}"
    if shape == "citi":
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
        tail = "".join(ctx.rng.choice(alphabet) for _ in range(9))
        return f"CITIN{tail}"
    return f"HDFCN{stamp}{ctx.rng.randrange(10**7):07d}"


def build(ctx: GenContext) -> None:
    cfg = ctx.cfg
    days = [cfg.start_date + timedelta(days=i) for i in range(cfg.days)]
    day_weights = [WEEKDAY_WEIGHTS[d.weekday()] for d in days]

    # Orders are dealt out to days first, then created day by day, so the
    # files come out in date order.
    per_day: dict[date, int] = {d: 0 for d in days}
    for day in ctx.rng.choices(days, weights=day_weights, k=cfg.n_orders):
        per_day[day] += 1

    for day in days:
        for _ in range(per_day[day]):
            _make_one(ctx, day)

    _batch_into_settlements(ctx)


def _make_one(ctx: GenContext, day: date) -> None:
    amount = _amount_paise(ctx)
    captured_at = _captured_at(ctx, day)
    order = Order(
        order_id=ctx.ids.order(),
        receipt=ctx.ids.receipt(day.year),
        created_at=captured_at - timedelta(minutes=ctx.rng.randrange(1, 40)),
        amount_paise=amount,
        status="paid",
    )
    ctx.orders[order.order_id] = order

    method, card_type, network, international = _method(ctx)
    payment = Payment(
        payment_id=ctx.ids.payment(),
        order_id=order.order_id,
        amount_paise=amount,
        method=method,
        card_type=card_type,
        card_network=network,
        international=international,
        captured_at=captured_at,
    )
    price(ctx, payment)
    ctx.payments[payment.payment_id] = payment


def price(ctx: GenContext, payment: Payment) -> None:
    """Charge the fee and GST the rate card asks for on the capture date."""
    quote = ctx.repricing(payment)
    payment.expected_fee_paise = quote.fee_paise
    payment.expected_tax_paise = quote.tax_paise
    payment.fee_paise = quote.fee_paise
    payment.tax_paise = quote.tax_paise


def _batch_into_settlements(ctx: GenContext) -> None:
    by_day: dict[date, list[str]] = {}
    for pid in sorted(ctx.payments):
        day = ctx.payments[pid].captured_at.date()
        by_day.setdefault(day, []).append(pid)

    for day in sorted(by_day):
        settled_at = ctx.cal.add_working_days(day, ctx.cfg.settlement_lag_days)
        settlement = Settlement(
            settlement_id=ctx.ids.settlement(),
            batch_date=day,
            settled_at=settled_at,
            utr=make_utr(ctx, settled_at),
            payment_ids=list(by_day[day]),
        )
        ctx.settlements[settlement.settlement_id] = settlement
        for pid in settlement.payment_ids:
            payment = ctx.payments[pid]
            payment.ledger_settlement_id = settlement.settlement_id
            ctx.add_recon_row(payment_row(ctx, payment, settlement))


def payment_row(ctx: GenContext, payment: Payment, settlement: Settlement) -> ReconRow:
    return ReconRow(
        entity_id=payment.payment_id,
        type="payment",
        debit=0,
        credit=payment.net_paise,
        amount=payment.amount_paise,
        fee=payment.fee_paise,
        tax=payment.tax_paise,
        on_hold=0,
        settled_at=settlement.settled_at,
        settlement_id=settlement.settlement_id,
        settlement_utr=settlement.utr,
        payment_id=payment.payment_id,
        order_id=payment.order_id,
    )


def refresh_payment_row(ctx: GenContext, payment: Payment) -> ReconRow | None:
    """Re-write a payment's recon row after its amount, fee or tax changed."""
    for row in ctx.recon:
        if row.type == "payment" and row.payment_id == payment.payment_id:
            row.amount = payment.amount_paise
            row.fee = payment.fee_paise
            row.tax = payment.tax_paise
            row.credit = 0 if row.on_hold else payment.net_paise
            row.order_id = payment.order_id
            return row
    return None
