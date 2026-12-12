"""GST_ON_EXEMPT_CARD: GST charged on the fee for a domestic card payment of
INR 2,000 or less, which the rate card exempts."""

from __future__ import annotations

from ..clean import refresh_payment_row
from ..context import GenContext
from ..models import Injection, Settlement
from ..money import pct_of_paise
from .base import Chaos


class GstOnExemptCard(Chaos):
    code = "GST_ON_EXEMPT_CARD"

    def _candidates(self, ctx: GenContext, settlement: Settlement):
        out = []
        for p in self.free_payments(ctx, settlement):
            quote = ctx.repricing(p)
            if quote.gst_exempt_by and quote.fee_paise > 0 and p.tax_paise == 0:
                out.append((p, quote))
        return out

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return bool(self._candidates(ctx, settlement))

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        candidates = self._candidates(ctx, settlement)
        if not candidates:
            return []
        payment, quote = ctx.rng.choice(candidates)
        ctx.claim("row_touched", payment.payment_id)

        wrong_tax = pct_of_paise(payment.fee_paise, quote.gst_pct)
        payment.tax_paise = wrong_tax
        refresh_payment_row(ctx, payment)

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[payment.payment_id],
                paise=wrong_tax,
                delta_paise=-wrong_tax,
                note=(
                    f"{payment.payment_id} is a domestic card payment of "
                    f"{payment.amount_paise} paise, exempt by {quote.gst_exempt_by}, "
                    f"but {wrong_tax} paise GST was charged"
                ),
                extra={
                    "exemption_id": quote.gst_exempt_by,
                    "fee_paise": payment.fee_paise,
                    "expected_tax_paise": 0,
                    "charged_tax_paise": wrong_tax,
                },
            )
        ]
