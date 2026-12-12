"""What a leak generator is.

One module per reason code. Each looks at the rows of one case and
returns exact candidates: the paise always come from the data, never from
a model. A generator that finds nothing returns nothing, which is a
perfectly good answer.
"""

from __future__ import annotations

from typing import Iterable, Protocol

from ..case import Candidate, Case, Finding
from ..view import FactsView


class LeakGenerator(Protocol):
    code: str

    def __call__(self, case: Case, facts: FactsView) -> Iterable[Candidate]:
        ...


class FindingGenerator(Protocol):
    code: str

    def __call__(self, case: Case, facts: FactsView) -> Iterable[Finding]:
        ...
