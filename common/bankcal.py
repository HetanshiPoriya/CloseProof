"""Working-day calendar.

Settlements are paid T+2 working days after capture. Weekends and the
bank holidays in config/holidays.yaml do not count.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

DEFAULT_HOLIDAYS = Path(__file__).resolve().parents[1] / "config" / "holidays.yaml"


class BankCalendar:
    def __init__(self, holidays: dict[date, str], timezone: str = "Asia/Kolkata") -> None:
        self.holidays = dict(holidays)
        self.timezone = timezone

    @classmethod
    def load(cls, path: str | Path = DEFAULT_HOLIDAYS) -> "BankCalendar":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        holidays: dict[date, str] = {}
        for item in raw.get("holidays") or []:
            d = item["date"]
            d = d if isinstance(d, date) else date.fromisoformat(str(d))
            holidays[d] = item.get("name", "holiday")
        return cls(holidays, raw.get("timezone", "Asia/Kolkata"))

    def is_working_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def why_closed(self, d: date) -> str | None:
        if d in self.holidays:
            return self.holidays[d]
        if d.weekday() == 5:
            return "Saturday"
        if d.weekday() == 6:
            return "Sunday"
        return None

    def next_working_day(self, d: date) -> date:
        nxt = d + timedelta(days=1)
        while not self.is_working_day(nxt):
            nxt += timedelta(days=1)
        return nxt

    def add_working_days(self, d: date, n: int) -> date:
        """T+n working days. n=0 returns d itself, pushed off a closed day."""
        cur = d
        while not self.is_working_day(cur):
            cur = self.next_working_day(cur)
        for _ in range(n):
            cur = self.next_working_day(cur)
        return cur

    def working_days_between(self, start: date, end: date) -> int:
        if end < start:
            return -self.working_days_between(end, start)
        n, cur = 0, start
        while cur < end:
            cur += timedelta(days=1)
            if self.is_working_day(cur):
                n += 1
        return n
