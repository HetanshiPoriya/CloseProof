"""The date-aware fee check.

For every settled payment, work out what the fee and the GST on it should
have been under the rate card in force on the day the payment was
captured, and compare. Any difference is an exception with the exact
paise involved.

This runs over every row, not only the rows that ended up in a match: a
settlement nobody could match still had its fee charged, and a merchant
still wants it back. The verifier does the same comparison inside check 6
for the rows it accepts, which gives us two independent implementations
that a test holds to the same answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.rate_card import RateCard
from store.db import Fact, FactStore


@dataclass
class FeeProblem:
    fact_id: str
    payment_id: str
    rule_id: str
    charged_fee_paise: int
    charged_tax_paise: int
    expected_fee_paise: int
    expected_tax_paise: int
    gst_exempt_by: str | None
    captured_on: str
    amount_paise: int

    @property
    def difference_paise(self) -> int:
        return (self.charged_fee_paise + self.charged_tax_paise) - (
            self.expected_fee_paise + self.expected_tax_paise
        )

    @property
    def reason_code(self) -> str:
        """GST charged where the card exempts it, or the wrong rate."""
        if (
            self.gst_exempt_by
            and self.charged_tax_paise != self.expected_tax_paise
            and self.charged_fee_paise == self.expected_fee_paise
        ):
            return "GST_ON_EXEMPT_CARD"
        return "FEE_RATE_MISMATCH"

    def explain(self) -> str:
        more = "more than" if self.difference_paise > 0 else "less than"
        text = (
            f"{self.payment_id} was charged "
            f"{self.charged_fee_paise + self.charged_tax_paise} paise in fee and "
            f"GST on {self.captured_on}, {more} the "
            f"{self.expected_fee_paise + self.expected_tax_paise} paise rule "
            f"{self.rule_id} asks for on that date"
        )
        if self.gst_exempt_by and self.charged_tax_paise != self.expected_tax_paise:
            text += f"; {self.gst_exempt_by} exempts this payment from GST"
        return text

    def to_json(self) -> dict:
        return {
            "fact_id": self.fact_id,
            "payment_id": self.payment_id,
            "reason_code": self.reason_code,
            "rule_id": self.rule_id,
            "charged_paise": self.charged_fee_paise + self.charged_tax_paise,
            "expected_paise": self.expected_fee_paise + self.expected_tax_paise,
            "difference_paise": self.difference_paise,
            "gst_exempt_by": self.gst_exempt_by,
            "captured_on": self.captured_on,
        }


@dataclass
class FeeCheck:
    rows_checked: int = 0
    problems: list[FeeProblem] = field(default_factory=list)
    unpriceable: list[dict] = field(default_factory=list)

    @property
    def difference_paise(self) -> int:
        return sum(p.difference_paise for p in self.problems)

    def to_json(self) -> dict:
        return {
            "rows_checked": self.rows_checked,
            "problems": [p.to_json() for p in self.problems],
            "unpriceable": self.unpriceable,
            "difference_paise": self.difference_paise,
        }


def check_fees(store: FactStore, rate_card: RateCard | None = None) -> FeeCheck:
    card = rate_card or RateCard.load()
    payments: dict[str, Fact] = {
        str(f.key("payment_id")): f for f in store.facts(source="payment")
    }
    out = FeeCheck()

    for row in store.facts(source="recon"):
        if row.kind != "recon_payment":
            continue
        payment = payments.get(str(row.key("payment_id")))
        if payment is None:
            out.unpriceable.append(
                {
                    "fact_id": row.fact_id,
                    "why": "no payment row, so there is no method to price it with",
                }
            )
            continue
        captured_on = payment.occurred_on or row.occurred_on
        if captured_on is None:
            out.unpriceable.append(
                {"fact_id": row.fact_id, "why": "no capture date"}
            )
            continue
        out.rows_checked += 1
        quote = card.quote(
            method=str(payment.key("method")),
            amount_paise=row.field("amount"),
            on=captured_on,
            card_type=payment.key("card_type"),
            international=bool(payment.key("international")),
        )
        if (row.field("fee"), row.field("tax")) == (quote.fee_paise, quote.tax_paise):
            continue
        out.problems.append(
            FeeProblem(
                fact_id=row.fact_id,
                payment_id=str(row.key("payment_id")),
                rule_id=quote.rule_id,
                charged_fee_paise=row.field("fee"),
                charged_tax_paise=row.field("tax"),
                expected_fee_paise=quote.fee_paise,
                expected_tax_paise=quote.tax_paise,
                gst_exempt_by=quote.gst_exempt_by,
                captured_on=captured_on.isoformat(),
                amount_paise=row.field("amount"),
            )
        )
    out.problems.sort(key=lambda p: p.fact_id)
    return out
