"""FEE_RATE_MISMATCH: the fee was charged at a rate that is not the one the
rate card gives for that method, band and date. Often a stale rate that
stayed in force after a rate change."""

from __future__ import annotations

from decimal import Decimal

from ..clean import refresh_payment_row
from ..context import GenContext
from ..models import Injection, Settlement
from ..money import pct_of_paise
from .base import Chaos

DRIFTS = ("+0.25", "+0.50", "-0.20", "+1.00")


class FeeRateMismatch(Chaos):
    code = "FEE_RATE_MISMATCH"

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        return [
            p
            for p in self.free_payments(ctx, settlement)
            if p.amount_paise >= 50000
        ]

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        payment = ctx.rng.choice(candidates)
        ctx.claim("row_touched", payment.payment_id)

        quote = ctx.repricing(payment)
        expected_pct = Decimal(quote.fee_pct)
        drift = Decimal(ctx.rng.choice(DRIFTS))
        charged_pct = expected_pct + drift
        if charged_pct <= 0:
            charged_pct = expected_pct + Decimal("0.25")

        charged_fee = pct_of_paise(payment.amount_paise, charged_pct)
        charged_tax = (
            0 if quote.gst_exempt_by else pct_of_paise(charged_fee, quote.gst_pct)
        )
        before = payment.fee_paise + payment.tax_paise
        payment.fee_paise = charged_fee
        payment.tax_paise = charged_tax
        refresh_payment_row(ctx, payment)
        after = charged_fee + charged_tax
        overcharge = after - before

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id],
                paise=abs(overcharge),
                delta_paise=-overcharge,
                note=(
                    f"{payment.payment_id} was charged {charged_pct}% but rule "
                    f"{quote.rule_id} says {expected_pct}% on "
                    f"{payment.captured_at.date().isoformat()}"
                ),
                extra={
                    "rule_id": quote.rule_id,
                    "expected_fee_pct": str(expected_pct),
                    "charged_fee_pct": str(charged_pct),
                    "expected_fee_paise": quote.fee_paise,
                    "charged_fee_paise": charged_fee,
                    "expected_tax_paise": quote.tax_paise,
                    "charged_tax_paise": charged_tax,
                    "direction": "overcharge" if overcharge > 0 else "undercharge",
                },
            )
        ]
