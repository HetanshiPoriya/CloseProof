"""Generator settings. One seed decides everything."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

DIFFICULTY_PROBLEMS = {"easy": 1, "medium": 2, "hard": 3}
DIFFICULTIES = tuple(DIFFICULTY_PROBLEMS)

METHOD_MIX = (
    ("upi", 55),
    ("card", 28),
    ("netbanking", 10),
    ("wallet", 7),
)


@dataclass
class GenConfig:
    seed: int = 100
    n_orders: int = 500
    days: int = 45
    start_date: date = date(2026, 10, 1)
    difficulty: str = "medium"
    chaos_rate: float = 0.40          # share of settlements given problems
    settlement_lag_days: int = 2      # T+2 working days
    ensure_all_codes: bool = True     # plant every reason code at least once
    loose_rate: float | None = None   # share of credits with no settlement
                                      # grouping in the files; None means
                                      # 0.15 on hard, 0 otherwise
    n_traps: int = 6
    bank_noise: bool = True       # the shop's other, unrelated bank activity
    out_dir: Path = Path("data/seed_100")
    rate_card_path: Path | None = None
    holidays_path: Path | None = None
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.difficulty not in DIFFICULTY_PROBLEMS:
            raise ValueError(
                f"difficulty must be one of {', '.join(DIFFICULTIES)}, "
                f"got {self.difficulty!r}"
            )
        if self.n_orders < 1:
            raise ValueError("n_orders must be at least 1")
        if self.days < 1:
            raise ValueError("days must be at least 1")
        if not 0.0 <= self.chaos_rate <= 1.0:
            raise ValueError("chaos_rate must be between 0 and 1")
        if self.loose_rate is None:
            self.loose_rate = 0.15 if self.difficulty == "hard" else 0.0
        if not 0.0 <= self.loose_rate <= 1.0:
            raise ValueError("loose_rate must be between 0 and 1")
        self.out_dir = Path(self.out_dir)
        if self.rate_card_path is not None:
            self.rate_card_path = Path(self.rate_card_path)
        if self.holidays_path is not None:
            self.holidays_path = Path(self.holidays_path)

    @property
    def problems_per_broken_settlement(self) -> int:
        return DIFFICULTY_PROBLEMS[self.difficulty]

    @property
    def garble_narrations(self) -> bool:
        return self.difficulty == "hard"

    def to_json(self) -> dict:
        return {
            "seed": self.seed,
            "n_orders": self.n_orders,
            "days": self.days,
            "start_date": self.start_date.isoformat(),
            "difficulty": self.difficulty,
            "chaos_rate": self.chaos_rate,
            "settlement_lag_days": self.settlement_lag_days,
            "ensure_all_codes": self.ensure_all_codes,
            "loose_rate": self.loose_rate,
            "n_traps": self.n_traps,
            "bank_noise": self.bank_noise,
            "tags": list(self.tags),
        }
