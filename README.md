# CloseProof

Reconciliation that proves every match, and says "I don't know" when it
cannot prove one.

A shop sold ₹50,000. The bank received ₹48,820. CloseProof finds where the
₹1,180 went, shows its working, and reports the cases it could not explain.
Our entry for the Razorpay AI Buildathon, Track 04: AI Finance Controller.

The design document is in [CloseProof design document.md](CloseProof%20design%20document.md).

## Status: phase 1 of 7

| Phase | What it is | State |
| --- | --- | --- |
| 1 | Chaos generator and answer key | **done** |
| 2 | Fact store, Tiers 1-2, verifier, scoring | next |
| 3 | Tier 3 subset-sum and the trap set | |
| 4 | Gap detective | |
| 5 | Baselines and full evaluation | |
| 6 | Rule learner | |
| 7 | Dashboard, Q&A, README and video | |

Phase 1 is done: all 14 reason codes plant correctly, every planted batch
is checked to the paisa before it is written, and the same seed always
produces byte-identical files.

## Make a planted batch

```bash
pip install -e ".[dev]"
make data SEED=100 N=500            # or: python -m generator.generate --seed 100 --n 500
make test
```

```text
CloseProof data  seed=100  difficulty=medium
  written to     data/seed_100
  orders 504  payments 501  recon rows 516  bank lines 60
  sales INR 6,540,087.34   bank credited INR 6,340,259.80   gap INR 199,827.54
  39 planted problems across 45 bank credits, 6 traps
```

Options: `--difficulty easy|medium|hard` (one, two or three overlapping
problems per broken settlement; `hard` also garbles bank text),
`--days`, `--chaos-rate`, `--traps`, `--no-noise`, `--rate-card`.

## What it writes

Five files that look like a real D2C shop's exports, and one that does not
leave the evaluation script.

| File | One row is |
| --- | --- |
| `orders.csv` | an order in the shop's system |
| `payments.csv` | a Razorpay payment |
| `settlement_recon.csv` | a line of Razorpay's Settlement Recon report |
| `bank_statement.csv` | a line of the shop's bank statement |
| `rate_card.yaml` | the fee rules in force, with start dates |
| `answer_key.json` | **the truth.** Never shown to CloseProof |

`manifest.json` holds the SHA-256 of each file, so "same seed, same data"
is something you can check rather than something we claim.

All money is an integer number of paise. Floats are never used for money.

## The 14 reason codes

The generator plants these, and the gap detective will use the same codes,
so scoring is a plain comparison.

| Reason code | What is planted |
| --- | --- |
| `CROSS_PERIOD_REFUND` | a refund started in one period, deducted in a later settlement |
| `FEE_ON_REFUND` | a fully refunded order whose fee and GST were kept |
| `PARTIAL_REFUND` | part of a payment refunded |
| `GST_ON_EXEMPT_CARD` | GST charged on a domestic card payment of ₹2,000 or less |
| `FEE_RATE_MISMATCH` | a fee charged at a rate the rate card does not give for that date |
| `DISPUTE_LOST_DEBIT` | a lost chargeback debited |
| `ON_HOLD_DEFERRED` | a payment held, then released in a later settlement |
| `ADJUSTMENT` | a Razorpay credit or debit adjustment |
| `ORPHAN_PAYMENT` | a payment with no order in the shop's system |
| `DUPLICATE_ORDER` | the same order saved twice, with one payment |
| `CAPTURE_DIFFERS_FROM_ORDER` | captured amount is not the order total |
| `HOLIDAY_DELAY` | the credit pushed past a weekend or bank holiday |
| `ROUNDING` | a one-paisa difference |
| `NARRATION_GARBLED` | bank text cut short or reformatted, so the UTR is hard to read |

One file per code, in [generator/chaos/](generator/chaos/). Adding a code
means adding a file and one line to the registry.

## Traps

Traps are decoys: data that tempts a lazy matcher into a wrong match. They
change nothing about how much money is owed, so falling for one is simply
being wrong. The trap score is reported on its own.

- `TWIN_PAYMENT_AMOUNT` — two payments of the same amount, settled the same day
- `TWIN_SETTLEMENT_NET` — two settlements whose credits are identical
- `ONE_PAISA_APART` — two credits one paisa apart, which any tolerance would merge
- `UTR_PREFIX_COLLISION` — two UTRs that differ only in their last two characters

## The answer key adds up

Before any file is written, the generator checks this identity for every
bank credit:

```text
ledger expected
  - the fee and GST the rate card asks for
  + the sum of the planted deltas
  == the credit the bank actually shows
```

If it does not hold, the generator raises and writes nothing. A wrong
answer key is worse than no answer key.

Each planted problem carries two numbers: `delta_paise`, its effect on the
credit, which is what the identity above uses; and `paise`, the headline
figure the gap detective must name. For `FEE_ON_REFUND` those differ on
purpose: the money moved is the refund, but the leak to explain is the fee
and GST that were kept.

Bank line *N* in file order is `BNK-000N` in the answer key.

## Layout

```text
generator/
  clean.py        step 1: clean orders, payments, settlements
  plant.py        step 2: pick settlements and plant chaos
  traps.py        step 3: plant decoys
  bank.py         step 4: write the bank statement
  answer_key.py   step 5: build the key and check it adds up
  writers.py      step 6: write the files, byte-stable
  rate_card.py    what the fee should have been, on that date
  bankcal.py      working days: T+2, weekends, bank holidays
  money.py        integer paise, half-up rounding
  chaos/          one file per reason code
config/
  rate_card.yaml  fee rules with start dates
  holidays.yaml   bank holidays
tests/            83 tests, including the invariant and determinism
```

## Honest reporting

We develop on seeds 1-10 and report on seeds 100-104, so nothing is tuned
on the seeds we publish. The generator itself is public, so anyone can
make harder data and try to break us.
