# CloseProof

Reconciliation that proves every match, and says "I don't know" when it
cannot prove one.

A shop sold ₹50,000. The bank received ₹48,820. CloseProof finds where the
₹1,180 went, shows its working, and reports the cases it could not explain.
Our entry for the Razorpay AI Buildathon, Track 04: AI Finance Controller.

The design document is in [CloseProof design document.md](CloseProof%20design%20document.md).

## Status: phase 3 of 7, and submittable

| Phase | What it is | State |
| --- | --- | --- |
| 1 | Chaos generator and answer key | **done** |
| 2 | Fact store, Tiers 1-2, verifier, scoring | **done** |
| 3 | Tier 3 subset-sum and the trap set | **done** |
| 4 | Gap detective | next |
| 5 | Baselines and full evaluation | |
| 6 | Rule learner | |
| 7 | Dashboard, Q&A, README and video | |

The design document calls the project submittable after phase 2, and it
is: CloseProof reconciles a batch end to end, proves every match with a
certificate a separate verifier re-checks, drafts the journal entries,
and lists what it could not explain.

## Run it

```bash
pip install -e ".[dev]"
make data SEED=100 N=500            # make a planted batch
make run BATCH=data/seed_100        # reconcile it
make eval                           # score seeds 100-104 against the answer keys
make trapset                        # score the decoys on their own
make test                           # 195 tests
```

Each target is also a plain command: `python -m generator.generate`,
`python -m run`, `python -m eval.score`, `python -m pytest`.

## Results

Seeds 100-104, 500 records, medium difficulty. The number to read first
is the second column.

| | Match rate | Wrong matches | Trap score | Honest unknowns | Records/s |
| --- | --- | --- | --- | --- | --- |
| average | 92.89% | **0** | 100% | 29 | 3,129 |
| worst seed (102) | 88.89% | **0** | 100% | 8 | 3,130 |
| hard difficulty | 91.11% | **0** | 100% | 31 | 1,379 |
| trap set | - | **0** | **100%** | - | - |

Hard difficulty also hides the settlement grouping on 15% of credits, so
Tier 3 has to rebuild it: 32 of those credits were closed by subset-sum
across the five seeds, every one of them naming exactly the right rows.

Every bank credit left unmatched is a planted one-paisa rounding
difference that CloseProof refuses to hide, or a credit that genuinely is
not a Razorpay settlement. Not one of them is a wrong answer dressed up
as a right one, and the full list is in
[eval/results/](eval/results/).

So the ceiling for Tiers 1 and 2 is set by the data, not the code: a
batch with more planted rounding and garbled UTRs scores lower, and
phase 4's gap detective is what closes those cases, by explaining the
gap instead of ignoring it.

## What a run does

```text
orders.csv  payments.csv  settlement_recon.csv  bank_statement.csv
        |
        v
  fact store          every row in paise, with its file, row number and row hash
        |
        v
  match engine        tier 1 keys and UTRs, tier 2 rules; proposes, never accepts
        |
        v
  verifier gate       six checks, 274 lines, no AI, its own code path
        |
        +--> certified matches, each with a certificate
        +--> diagnosed exceptions, with the paise and what to do
        +--> honest unknowns, listed in full
```

Outputs land in `out/<batch>/`: `run_report.json`, `exceptions.csv` and
`.json`, `journal_entries.json`, `certificates.json`, `audit_log.json`.

### The three links

| Link | Closed by | Hard cases it hands on |
| --- | --- | --- |
| order to payment | `order_id` | duplicates, orphans, coupon differences |
| payment to settlement line | `payment_id` | holds, releases |
| settlement to bank credit | UTR read out of the bank text, then the rules, then subset-sum | garbled text, missing UTR, holiday delays |

### Tier 3: subset-sum

When the files do not say which lines make up a credit - no
`settlement_id`, no UTR, or only a payments export - CloseProof finds
which group of amounts adds up to it, to the paisa. Refunds count as
negative amounts, so a group can include them.

It is used only when the answer is unique **in both directions**: one
group for this credit, and one credit for this group. A second
possibility anywhere means the case goes to a person. Candidates come
from a date window that starts at zero days and only widens when nothing
fits at all, because widening can add answers but never remove one.

Two backends give the same answers: OR-Tools CP-SAT, and an exact
depth-first search for when it is not installed. A property test holds
them to the same verdict.

### The trap set

```bash
make trapset
```

A fixed batch of nothing but decoys, scored on its own, because the match
rate cannot show whether a system ever answers when it should not.

| Decoy | What it is | Must |
| --- | --- | --- |
| `SUBSET_TWO_WAYS` | INR 3,000 is one line, and also two others together | refuse |
| `TWIN_SETTLEMENT_NET` | two settlements and two credits, all the same amount, no UTR | refuse |
| `ONE_PAISA_APART` | two credits one paisa apart, no UTR | match both, exactly |
| `UTR_PREFIX_COLLISION` | UTRs differing in their last two characters, text cut off | refuse |
| `DECOY_CREDIT_SAME_AMOUNT` | a direct customer payment of the settled amount, same day | match the one that names Razorpay |
| `TWO_RAZORPAY_CREDITS` | the same, but both credits name Razorpay | refuse |
| `SUBSET_WITH_REFUND` | the only group that fits includes a refund | match that group |

Three of the seven have a right answer and it must be found: a system
that refused everything would score 100% on refusals and be useless.

### What the verifier checks

1. the facts exist, and still match the source rows it re-reads itself
2. the signed terms add up to the target, to 0 paise, in integers
3. no row is already part of another accepted certificate for that link
4. every term falls inside the allowed window around the target's date
5. every reason cited passes its own check; an uncheckable reason is refused
6. every fee used is compared with the rate card in force on that date

Terms carry no amounts. They name a field of a row and a sign, and the
verifier looks up every number itself.

### What phase 2 can already diagnose

Five of the 14 reason codes, from keys and the rate card alone, with no
AI and no guessing:

| Reason code | Proved by |
| --- | --- |
| `ORPHAN_PAYMENT` | a payment with no order row |
| `DUPLICATE_ORDER` | two orders, one receipt, one payment |
| `CAPTURE_DIFFERS_FROM_ORDER` | the order total and the captured amount disagree |
| `FEE_RATE_MISMATCH` | the fee charged is not the rate card's fee for that date |
| `GST_ON_EXEMPT_CARD` | GST on a payment the rate card exempts |

The other nine are listed as unexplained with the gap in paise, which is
exactly what the gap detective takes in phase 4. `make eval` prints the
per-code table, so nothing is quietly left out.

## The fact store

SQLite by default, so the repo clones and runs with no server:

```bash
CLOSEPROOF_DB_URL=postgresql+psycopg://user:pass@localhost/closeproof make run
```

| Table | Holds |
| --- | --- |
| `facts` | every input row, in paise, with file, row number and row hash |
| `matches` | accepted links, each tied to one certificate |
| `certificates` | the equation, its terms, the tier that proposed it, the verdict |
| `exceptions` | reason code, rows, paise, suggested action, status |
| `rules` | the rules in force (learned ones from phase 6) |
| `audit_log` | one entry per decision, each holding the hash of the one before |
| `runs` | one row per run, with its report |

## Make a planted batch

```text
CloseProof data  seed=100  difficulty=medium
  written to     data/seed_100
  orders 504  payments 501  recon rows 516  bank lines 60
  sales INR 6,227,915.14   bank credited INR 6,035,385.33   gap INR 192,529.81
  39 planted problems across 45 bank credits, 6 traps
```

The generator options: `--difficulty easy|medium|hard` (one, two or three overlapping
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
common/           money, the working-day calendar, the rate card
store/            the fact store: schema and queries
ingest/           CSV -> validated rows -> facts
match/            tier1_keys, tier2_rules, tier3_subset, subsetsum, the index
checks/           the date-aware fee check, over every row
verifier/         the gate: six checks, and the reason checks
outputs/          exception queue, journal drafts, run report
eval/             scoring against the answer key
run.py            `make run`: the whole pipeline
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
tests/            195 tests, including the invariant, determinism,
                  property-based attacks on the verifier, and both
                  subset-sum backends held to the same answers
```

## Limits we state openly

- A credit whose UTR is unreadable, whose amount is not unique in the
  date window, and whose lines cannot be rebuilt by a unique subset sum
  is left unmatched on purpose.
- A one-paisa difference is never matched. It is reported instead, which
  is the behaviour we want and the main reason the match rate is not
  higher.
- Nine of the 14 reason codes are not yet diagnosed. They are listed as
  unexplained with the gap, never guessed at.
- Partial refunds, disputes and adjustments are proved inside the
  settlement equation rather than linked one to one, because a partial
  refund has no equation of its own until the detective supplies one.
- `make eval` scores one system. The five-system table, including the
  LLM-only baseline, is phase 5.

## Honest reporting

We develop on seeds 1-10 and report on seeds 100-104, so nothing is tuned
on the seeds we publish. The generator itself is public, so anyone can
make harder data and try to break us.
