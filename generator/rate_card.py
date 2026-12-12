"""Moved to `common.rate_card`. Kept so the generator reads the same as
the rest of CloseProof: one definition of money, dates and fees."""

from common.rate_card import (
    DEFAULT_RATE_CARD,
    WILDCARD,
    Exemption,
    Quote,
    RateCard,
    RateCardError,
    Rule,
)
