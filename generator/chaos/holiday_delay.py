"""HOLIDAY_DELAY: the settlement is pushed past a weekend or a bank holiday,
so the credit lands on a later date than T+2 suggests. No money is lost;
only the date moves, which is enough to break a date-equality matcher."""

from __future__ import annotations

from datetime import timedelta

from ..context import GenContext
from ..models import Injection, Settlement
from .base import Chaos

MAX_LOOKAHEAD_DAYS = 7


class HolidayDelay(Chaos):
    code = "HOLIDAY_DELAY"

    def _target(self, ctx: GenContext, settlement: Settlement):
        day = settlement.settled_at
        for _ in range(MAX_LOOKAHEAD_DAYS):
            day += timedelta(days=1)
            reason = ctx.cal.why_closed(day)
            if reason:
                return ctx.cal.next_working_day(day), reason, day
        return None

    def applies(self, ctx: GenContext, settlement: Settlement) -> bool:
        if ctx.tweak(settlement.settlement_id).delay_days:
            return False
        return self._target(ctx, settlement) is not None

    def plant(self, ctx: GenContext, settlement: Settlement) -> list[Injection]:
        target = self._target(ctx, settlement)
        if target is None:
            return []
        new_date, reason, closed_day = target
        original = settlement.settled_at
        delay = (new_date - original).days

        settlement.settled_at = new_date
        settlement.delay_days = delay
        tweak = ctx.tweak(settlement.settlement_id)
        tweak.delay_days = delay
        tweak.delay_reason = reason

        return [
            Injection(
                code=self.code,
                settlement_id=settlement.settlement_id,
                rows=[settlement.settlement_id],
                paise=0,
                delta_paise=0,
                note=(
                    f"{settlement.settlement_id} was due on "
                    f"{original.isoformat()} but {closed_day.isoformat()} is "
                    f"{reason}, so the credit lands on {new_date.isoformat()}"
                ),
                extra={
                    "expected_settled_at": original.isoformat(),
                    "actual_settled_at": new_date.isoformat(),
                    "delay_days": delay,
                    "reason": reason,
                },
            )
        ]
