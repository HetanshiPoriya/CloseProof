"""Shared, boring building blocks: money, the working-day calendar and the
rate card.

These sit outside both the generator and the engine on purpose. The
generator is test data; the engine and the verifier must not import it.
What they share is this: how money is counted, when banks are open, and
what a fee should have been.
"""

from .bankcal import BankCalendar
from .money import paise_csv, pct_of_paise, rupees
from .rate_card import Quote, RateCard, RateCardError, Rule

__all__ = [
    "BankCalendar",
    "RateCard",
    "RateCardError",
    "Rule",
    "Quote",
    "pct_of_paise",
    "rupees",
    "paise_csv",
]
