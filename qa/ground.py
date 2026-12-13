"""The grounding gate.

Any sentence shown to a person - whether a template wrote it or a model
did - is read back for money. Every amount in it must be an amount the
cited certificate actually contains. One that is not is the exact failure
the AccountingBench work found in models left alone with a ledger: a
number invented to make the story balance.

Reading money out of English is deliberately generous. A gate that
misses an amount lets an invention through, so anything that could be
money is treated as money, and a false alarm only costs us the model's
wording.
"""

from __future__ import annotations

import re

# 1,234.56 | 1234 | 48,820.00 - with or without a currency marker.
AMOUNT = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\w])")

# Amounts that say nothing about money and must not raise an alarm:
# counts of rows, dates, percentages and the ids money hides behind are
# all written as digits too.
SAFE = re.compile(
    r"\d{4}-\d{2}-\d{2}"            # a date
    r"|\d+(?:\.\d+)?\s?%"           # a percentage
    r"|\b(?:pay|order|setl|rfnd|txn)_\d+"  # a row id
    r"|\b[A-Z]{2,8}-[\w-]+"         # CERT-0001, EXC-0005, RCPT-2026-0015, RC-UPI-V1
    r"|\b\d{10,}\b"                  # a UTR or reference number
)


def _candidates(text: str) -> list[str]:
    masked = SAFE.sub(" ", text)
    return AMOUNT.findall(masked)


def to_paise(token: str) -> int | None:
    """Read '48,820.00' as paise. None if it is not an amount at all."""
    clean = token.replace(",", "")
    try:
        whole, _, frac = clean.partition(".")
        frac = (frac + "00")[:2]
        return int(whole) * 100 + int(frac)
    except ValueError:
        return None


def ungrounded_amounts(text: str, allowed_paise: set[int]) -> list[str]:
    """The amounts in this text that the certificate cannot account for.

    An amount counts as grounded if it appears in the certificate either
    as rupees or as paise, because a sentence may say "INR 488.20" or
    "48820 paise" for the same money. Small bare integers are read as a
    count of rows, not as rupees, which is why a sentence may say
    "3 payments" without being refused.
    """
    bad: list[str] = []
    for token in _candidates(text):
        paise = to_paise(token)
        if paise is None or paise == 0:
            continue      # saying "nothing" invents nothing
        bare_small = "," not in token and "." not in token and int(token) < 1000
        if bare_small:
            continue
        if paise in allowed_paise or paise // 100 in allowed_paise:
            continue
        if "." not in token and int(token.replace(",", "")) in allowed_paise:
            continue
        bad.append(token)
    return bad
