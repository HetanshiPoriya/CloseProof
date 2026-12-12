"""Every input row is validated before it becomes a fact.

CSV gives us strings. These models say what each column must be, and
refuse anything else: a money column with a decimal point, a date that is
not a date, a row type we do not know. A row that fails is reported, not
guessed at.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, field_validator


def _paise(value: object) -> int:
    """Money is whole paise. A decimal point here is a bug upstream."""
    if isinstance(value, bool):
        raise ValueError("money cannot be a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        raise ValueError("money must not be a float")
    text = str(value).strip()
    if text == "":
        return 0
    if "." in text:
        raise ValueError(f"money must be whole paise, got {text!r}")
    return int(text)


def _optional_text(value: object) -> str | None:
    text = "" if value is None else str(value).strip()
    return text or None


def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no", ""}:
        return False
    raise ValueError(f"not a true/false flag: {value!r}")


def _as_date(value: object) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


Paise = Annotated[int, BeforeValidator(_paise)]
OptText = Annotated[str | None, BeforeValidator(_optional_text)]
Flag = Annotated[bool, BeforeValidator(_flag)]
OptDate = Annotated[date | None, BeforeValidator(_as_date)]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OrderRow(Row):
    order_id: str
    receipt: str
    created_at: datetime
    amount_paise: Paise
    status: str

    @field_validator("amount_paise")
    @classmethod
    def not_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("an order cannot be for a negative amount")
        return value


class PaymentRow(Row):
    payment_id: str
    order_id: OptText
    amount_paise: Paise
    method: str
    card_type: OptText
    card_network: OptText
    international: Flag
    captured_at: datetime


class ReconRow(Row):
    entity_id: str
    type: Literal["payment", "refund", "adjustment", "transfer"]
    debit: Paise
    credit: Paise
    amount: Paise
    fee: Paise
    tax: Paise
    on_hold: Paise
    settled_at: OptDate
    settlement_id: OptText
    settlement_utr: OptText
    payment_id: OptText
    order_id: OptText
    dispute_id: OptText

    @field_validator("on_hold")
    @classmethod
    def is_a_flag(cls, value: int) -> int:
        if value not in (0, 1):
            raise ValueError("on_hold must be 0 or 1")
        return value


class BankRow(Row):
    txn_date: OptDate
    value_date: OptDate
    narration: str
    ref_no: OptText
    credit_paise: Paise
    debit_paise: Paise


ROW_MODELS = {
    "orders.csv": OrderRow,
    "payments.csv": PaymentRow,
    "settlement_recon.csv": ReconRow,
    "bank_statement.csv": BankRow,
}
