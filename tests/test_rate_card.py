"""The rate card decides what the fee should have been, on that date."""

from __future__ import annotations

from datetime import date

import pytest

from generator.rate_card import RateCard, RateCardError, Rule

BEFORE_CHANGE = date(2026, 10, 15)
AFTER_CHANGE = date(2026, 11, 15)


@pytest.fixture(scope="module")
def card() -> RateCard:
    return RateCard.load()


def test_design_document_example(card: RateCard):
    """INR 10,000 card payment at 2%: fee 200, GST 36, net 9,764."""
    quote = card.quote("card", 1000000, BEFORE_CHANGE, card_type="credit")
    assert (quote.fee_paise, quote.tax_paise) == (20000, 3600)
    assert 1000000 - quote.total_paise == 976400


def test_gst_exemption_on_small_domestic_card(card: RateCard):
    quote = card.quote("card", 200000, BEFORE_CHANGE, card_type="credit")
    assert quote.fee_paise == 4000
    assert quote.tax_paise == 0
    assert quote.gst_exempt_by == "GST-EXEMPT-DOM-CARD-2K"


def test_gst_charged_just_above_the_exempt_band(card: RateCard):
    quote = card.quote("card", 200100, BEFORE_CHANGE, card_type="credit")
    assert quote.gst_exempt_by is None
    assert quote.tax_paise > 0


def test_exemption_does_not_cover_international_cards(card: RateCard):
    quote = card.quote(
        "card", 150000, BEFORE_CHANGE, card_type="credit", international=True
    )
    assert quote.gst_exempt_by is None
    assert quote.rule_id == "RC-CARD-INTL-V1"


def test_rate_change_is_date_aware(card: RateCard):
    before = card.quote("upi", 500000, BEFORE_CHANGE)
    after = card.quote("upi", 500000, AFTER_CHANGE)
    assert (before.rule_id, before.fee_paise) == ("RC-UPI-V1", 0)
    assert (after.rule_id, after.fee_paise) == ("RC-UPI-V2", 4000)


def test_bands_pick_the_right_debit_card_rule(card: RateCard):
    small = card.quote("card", 150000, BEFORE_CHANGE, card_type="debit")
    large = card.quote("card", 300000, BEFORE_CHANGE, card_type="debit")
    assert small.rule_id == "RC-CARD-DEBIT-SMALL-V1"
    assert large.rule_id == "RC-CARD-DEBIT-LARGE-V1"


def test_unknown_method_is_an_error_not_a_guess(card: RateCard):
    with pytest.raises(RateCardError):
        card.quote("cheque", 100000, BEFORE_CHANGE)


def test_future_rule_is_not_used_early(card: RateCard):
    with pytest.raises(RateCardError):
        card.quote("upi", 500000, date(2025, 12, 31))


def test_ambiguous_rate_card_is_refused():
    twin = [
        Rule("A", "upi", "*", None, 0, None, "1.00", "18.00", date(2026, 1, 1)),
        Rule("B", "upi", "*", None, 0, None, "2.00", "18.00", date(2026, 1, 1)),
    ]
    with pytest.raises(RateCardError, match="ambiguous"):
        RateCard(twin, []).quote("upi", 100000, date(2026, 6, 1))
