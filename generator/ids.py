"""Stable, readable identifiers.

Ids are sequential and zero padded, so files sort the way a person reads
them and diffs between two runs of the same seed stay empty.
"""

from __future__ import annotations

from itertools import count
from typing import Iterator


class IdFactory:
    """Hands out ids per prefix: order_0001, pay_0001, ..."""

    def __init__(self, width: int = 4) -> None:
        self._width = width
        self._counters: dict[str, Iterator[int]] = {}

    def next(self, prefix: str) -> str:
        it = self._counters.setdefault(prefix, count(1))
        return f"{prefix}{next(it):0{self._width}d}"

    def order(self) -> str:
        return self.next("order_")

    def payment(self) -> str:
        return self.next("pay_")

    def refund(self) -> str:
        return self.next("rfnd_")

    def settlement(self) -> str:
        return self.next("setl_")

    def dispute(self) -> str:
        return self.next("dspt_")

    def adjustment(self) -> str:
        return self.next("adj_")

    def bank_line(self) -> str:
        return self.next("BNK-")

    def receipt(self, year: int) -> str:
        return f"RCPT-{year}-{self.next('r')[1:]}"
