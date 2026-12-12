"""Settlements are paid T+2 working days later, skipping weekends and bank
holidays."""

from __future__ import annotations

from datetime import date

import pytest

from generator.bankcal import BankCalendar


@pytest.fixture(scope="module")
def cal() -> BankCalendar:
    return BankCalendar.load()


def test_weekends_are_closed(cal: BankCalendar):
    assert not cal.is_working_day(date(2026, 10, 3))   # Saturday
    assert not cal.is_working_day(date(2026, 10, 4))   # Sunday
    assert cal.is_working_day(date(2026, 10, 5))       # Monday


def test_listed_holiday_is_closed(cal: BankCalendar):
    assert not cal.is_working_day(date(2026, 10, 2))   # Gandhi Jayanti
    assert cal.why_closed(date(2026, 10, 2)) == "Gandhi Jayanti"


def test_t_plus_two_skips_a_weekend(cal: BankCalendar):
    # Friday 9 Oct 2026 + 2 working days is Tuesday 13 Oct.
    assert cal.add_working_days(date(2026, 10, 9), 2) == date(2026, 10, 13)


def test_t_plus_two_skips_a_holiday_and_a_weekend(cal: BankCalendar):
    # Thursday 1 Oct: 2 Oct is a holiday, 3-4 Oct a weekend.
    assert cal.add_working_days(date(2026, 10, 1), 2) == date(2026, 10, 6)


def test_a_batch_captured_on_a_closed_day_waits(cal: BankCalendar):
    assert cal.add_working_days(date(2026, 10, 3), 0) == date(2026, 10, 5)


def test_working_days_between_is_symmetric(cal: BankCalendar):
    a, b = date(2026, 10, 1), date(2026, 10, 13)
    assert cal.working_days_between(a, b) == -cal.working_days_between(b, a)
