"""`python -m generator.generate` — make one planted batch.

    make data SEED=100 N=500

The five input files look like a real shop's exports. The sixth file,
answer_key.json, holds the truth and is read only by the evaluation
script.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from . import bank, clean, loose, plant, traps
from .answer_key import build as build_answer_key
from .chaos import REASON_CODES
from .config import DIFFICULTIES, GenConfig
from .context import GenContext
from .money import rupees
from .writers import write_all


def generate(cfg: GenConfig) -> tuple[GenContext, dict, dict]:
    """Run every step in a fixed order and write the files."""
    ctx = GenContext.build(cfg)
    clean.build(ctx)                 # 1. clean data
    unplanted = plant.plant_all(ctx)  # 2. plant problems
    traps.plant_all(ctx)             # 3. plant traps
    bank.build(ctx)                  # 4. the bank statement
    key = build_answer_key(ctx, unplanted)   # 5. the answer key, checked
    key = loose.apply(ctx, key)      # 5b. lose some settlement groupings
    manifest = write_all(ctx, key)   # 6. write the files
    return ctx, key, manifest


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m generator.generate",
        description="CloseProof chaos data generator",
    )
    p.add_argument("--seed", type=int, default=100)
    p.add_argument("--n", type=int, default=500, help="number of orders")
    p.add_argument("--days", type=int, default=45, help="length of the window")
    p.add_argument("--start", type=str, default="2026-10-01", help="first sales day")
    p.add_argument("--difficulty", choices=DIFFICULTIES, default="medium")
    p.add_argument("--chaos-rate", type=float, default=0.40)
    p.add_argument("--traps", type=int, default=6)
    p.add_argument(
        "--loose-rate",
        type=float,
        default=None,
        help="share of bank credits whose rows carry no settlement_id "
        "(default: 0.15 on hard, 0 otherwise)",
    )
    p.add_argument("--out", type=str, default=None, help="output directory")
    p.add_argument("--rate-card", type=str, default=None)
    p.add_argument("--holidays", type=str, default=None)
    p.add_argument("--no-noise", action="store_true", help="no unrelated bank lines")
    p.add_argument("--allow-missing-codes", action="store_true")
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    cfg = GenConfig(
        seed=args.seed,
        n_orders=args.n,
        days=args.days,
        start_date=date.fromisoformat(args.start),
        difficulty=args.difficulty,
        chaos_rate=args.chaos_rate,
        n_traps=args.traps,
        loose_rate=args.loose_rate,
        bank_noise=not args.no_noise,
        out_dir=Path(args.out) if args.out else Path(f"data/seed_{args.seed}"),
        rate_card_path=args.rate_card,
        holidays_path=args.holidays,
    )
    ctx, key, manifest = generate(cfg)

    missing = key["unplanted_codes"]
    if missing and not args.allow_missing_codes:
        print(
            "ERROR: these reason codes could not be planted: "
            + ", ".join(missing)
            + "\nTry a longer window (--days) or more orders (--n)."
        )
        return 1

    if not args.quiet:
        _report(cfg, key)
    return 0


def _report(cfg: GenConfig, key: dict) -> None:
    totals = key["totals"]
    print(f"CloseProof data  seed={cfg.seed}  difficulty={cfg.difficulty}")
    print(f"  written to     {cfg.out_dir}")
    print(
        f"  orders {totals['orders']}  payments {totals['payments']}  "
        f"recon rows {totals['recon_rows']}  bank lines {totals['bank_lines']}"
    )
    print(
        f"  sales INR {rupees(totals['gross_sales_paise'])}   "
        f"bank credited INR {rupees(totals['bank_credited_paise'])}   "
        f"gap INR {rupees(totals['total_gap_paise'])}"
    )
    print(
        f"  {totals['planted_problems']} planted problems across "
        f"{totals['bank_credits']} bank credits, {totals['traps']} traps"
    )
    print("  planted by reason code:")
    counts = key["planted_counts"]
    width = max(len(c) for c in REASON_CODES)
    for code in REASON_CODES:
        print(f"    {code.ljust(width)}  {counts.get(code, 0)}")


if __name__ == "__main__":
    raise SystemExit(main())
