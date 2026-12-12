"""NARRATION_GARBLED: the bank's description is cut short or reformatted, so
the UTR is hard or impossible to read out of it."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos


class NarrationGarbled(Chaos):
    code = "NARRATION_GARBLED"

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        return not ctx.tweak(settlement.settlement_id).garble

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        ctx.tweak(settlement.settlement_id).garble = True
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[settlement.settlement_id],
                paise=0,
                delta_paise=0,
                note=(
                    f"the bank text for {settlement.settlement_id} is garbled, so "
                    f"its UTR {settlement.utr} cannot be read in full"
                ),
                extra={"utr": settlement.utr},
            )
        ]
