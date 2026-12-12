"""ROUNDING: the bank credit is one paisa away from the recon net. Small
enough that a tolerance would hide it, which is exactly why CloseProof
reports it instead."""

from __future__ import annotations

from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos


class Rounding(Chaos):
    code = "ROUNDING"

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        tweak = ctx.tweak(settlement.settlement_id)
        return tweak.rounding_paise == 0 and ctx.credit_paise(settlement.settlement_id) > 1

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        offset = ctx.rng.choice([1, -1])
        ctx.tweak(settlement.settlement_id).rounding_paise = offset
        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[settlement.settlement_id],
                paise=1,
                delta_paise=offset,
                note=(
                    f"the credit for {settlement.settlement_id} is 1 paisa "
                    f"{'over' if offset > 0 else 'short'} of the recon net"
                ),
                extra={"offset_paise": offset},
            )
        ]
