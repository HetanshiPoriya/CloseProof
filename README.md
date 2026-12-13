# CloseProof

Reconciliation that proves every match, and says "I don't know" when it
cannot prove one.

A shop sold ₹50,000. The bank received ₹48,820. CloseProof finds where the
₹1,180 went, shows its working, and reports the cases it could not explain.
Our entry for the Razorpay AI Buildathon, Track 04: AI Finance Controller.

The design document is in [CloseProof design document.md](CloseProof%20design%20document.md).

## Status: phase 6 of 7, and submittable

| Phase | What it is | State |
| --- | --- | --- |
| 1 | Chaos generator and answer key | **done** |
| 2 | Fact store, Tiers 1-2, verifier, scoring | **done** |
| 3 | Tier 3 subset-sum and the trap set | **done** |
| 4 | Gap detective | **done** |
| 5 | Baselines and full evaluation | **done** |
| 6 | Rule learner | **done** |
| 7 | Dashboard, Q&A, README and video | next |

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
make baselines                      # the same data, every system, one table
make tamper                         # what the verifier catches when a file changes
make learn                          # learn rules from the development seeds
make test                           # 251 tests
```

Each target is also a plain command: `python -m generator.generate`,
`python -m run`, `python -m eval.score`, `python -m eval.baselines`,
`python -m eval.tamper`, `python -m learn`, `python -m pytest`.

## Results

Seeds 100-104, 500 records, medium difficulty. The number to read first
is the second column.

| | Match rate | Wrong matches | Trap score | Honest unknowns | Records/s |
| --- | --- | --- | --- | --- | --- |
| average | **100.00%** | **0** | 100% | 6 | 714 |
| worst seed | 100.00% | **0** | 100% | 2 | 666 |
| hard difficulty | 96.45% | **0** | 100% | 28 | 506 |
| 5,000 orders (15,081 records) | 100.00% | **0** | 100% | 0 | 1,555 |
| trap set | - | **0** | **100%** | - | - |

Those records-per-second figures are lower than phase 3 reported, and
deliberately: the subset-sum search no longer stops on a wall clock, so
a slow machine now gives the same verdict as a fast one instead of
quietly losing matches. Reproducibility was worth the throughput; see
DECISIONS.md.

Every one of the 6 remaining unknowns on medium is a bank credit that
genuinely is not a Razorpay settlement - the shop's other income, which
there is no right answer to match. Six more used to be on that list and
are now named, by a rule CloseProof learned for itself and had to prove
before it could use; see "Rules CloseProof learned for itself" below. The
full list, with what the answer key says about each, is in
[eval/results/](eval/results/).

All 14 reason codes are now diagnosed, and on the five reporting seeds at
500 records every planted problem is named correctly:

| Reason code | Named correctly |
| --- | --- |
| `CROSS_PERIOD_REFUND` | 10 / 10 |
| `FEE_ON_REFUND` | 11 / 11 |
| `PARTIAL_REFUND` | 8 / 8 |
| `GST_ON_EXEMPT_CARD` | 10 / 10 |
| `FEE_RATE_MISMATCH` | 20 / 20 |
| `DISPUTE_LOST_DEBIT` | 15 / 15 |
| `ON_HOLD_DEFERRED` | 26 / 26 |
| `ADJUSTMENT` | 14 / 14 |
| `ORPHAN_PAYMENT` | 13 / 13 |
| `DUPLICATE_ORDER` | 16 / 16 |
| `CAPTURE_DIFFERS_FROM_ORDER` | 11 / 11 |
| `HOLIDAY_DELAY` | 11 / 11 |
| `ROUNDING` | 16 / 16 |
| `NARRATION_GARBLED` | 7 / 7 |

No reason code was ever named wrongly, on either difficulty: a diagnosis
is either proved or withheld.

Hard difficulty is lower on purpose: it hides the settlement grouping on
15% of credits, so Tier 3 has to rebuild it by subset-sum, and it refuses
rather than guess when two groups fit. 28 of those credits were closed
across the five seeds, every one naming exactly the right rows, and the
per-code table there reads 275 of 289 with 0 wrongly named - the misses
all sit inside a batch whose credit could not be matched at all, so
there was no gap to explain.

Phase 3 reported 92.89% on medium with 29 unknowns. What closed the
difference was not a looser match: it was explaining the gap. A
settlement a paisa away from its credit is now matched **with the paisa
declared**, which is the only residual the verifier allows.

## Every system, on the same data

```bash
make baselines                 # or: python -m eval.baselines --difficulty hard
```

Hard difficulty, 500 records, seeds 100-104. Each system reconciles the
same batches and is scored by the same scorer.

| System | Match rate | Wrong matches | Reasons named | Unknowns |
| --- | --- | --- | --- | --- |
| `rules_only` - keys and rules, nothing else | 76.89% | **0** | 97 / 289 | 56 |
| `no_detective` - the three tiers, gaps left open | 89.33% | **0** | 97 / 289 | 44 |
| `no_verifier` - the same proposals, nothing checking them | 96.45% | **0** | 275 / 289 | 28 |
| `llm_only` - a model matches the credits | not run | - | - | - |
| `closeproof_llm_words` - CloseProof, wording from a model | 96.45% | **0** | 275 / 289 | 28 |
| **`closeproof`** | **96.45%** | **0** | **275 / 289** | **28** |

Three things in that table are worth more than the headline:

**`llm_only` is not run, and is not a number.** The runner is in
[eval/llm_only.py](eval/llm_only.py) and takes the same files, the same
date windows and temperature zero. It needs a provider, and this
environment has no API key, so the row says "not run" rather than a
figure nobody can reproduce. Run it with `CLOSEPROOF_LLM=anthropic` and
an `ANTHROPIC_API_KEY` set.

**`closeproof_llm_words` is identical, line for line, and that is the
result.** A model wrote the sentences a person reads; it changed no match,
no paisa and no reason code, because it is only ever given a sentence
template to improve and never a number. A test asserts the two rows
agree, so if a model ever reaches the money, the build fails.

**`no_verifier` scores the same as `closeproof`, and we are reporting
that.** On planted data the tiers never propose a wrong match, so there
is nothing for the gate to catch. That is an honest result and it is not
what the gate is for:

```bash
make tamper
```

500 records, 1,042 certificates, ten rows edited each time:

| A file changes after the facts were loaded | Certificates refused |
| --- | --- |
| a fee column corrected after the fact | 12 |
| an order re-exported at a different total | 10 |
| the first rows of the settlement report lost | 545 |

The verifier re-reads the source files and re-adds every sum itself, so a
certificate that was true when it was written is refused once the row
behind it has changed. With the gate off, all 567 are published as
proved. (Losing rows moves every row number after them, which is why
that last number is large: a row's identity includes where it came
from.)

Beyond that, [tests/test_verifier_attacks.py](tests/test_verifier_attacks.py)
builds thousands of tampered certificates with Hypothesis - flipped
signs, swapped fields, dropped terms, moved targets - and holds the gate
to one property: **a certificate is accepted if and only if its terms
really add up to its target.**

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
  verifier gate       six checks, no AI, its own code path
        |
        v
  gap detective       why the books and the bank differ; proposes, never accepts
        |
        v
  verifier gate       the same gate, on the detective's certificates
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

### Rules CloseProof learned for itself

```bash
make learn                     # seeds 1-5; it refuses to touch 100-104
```

Two hand-written rules ship in [config/rules.yaml](config/rules.yaml).
Everything else about a particular bank feed has to be learned from that
feed, and the learner does it in a way a person can audit:

1. **Observe** past batches. Which credits went with a settlement, which
   did not, what words were on them, how much of each UTR the bank text
   actually showed.
2. **Propose** candidates as data, in the same YAML shape a human would
   write.
3. **Backtest** each one on a past batch, with **the verifier as the only
   judge**: every certificate it causes must be accepted, it must add no
   ambiguity, and it must close at least one case. The answer key is
   never opened - a test greps the learner's source to keep it honest.
4. **Shadow** it for three batches, counting what it would have done and
   publishing none of it.
5. **Promote** it, into [config/learned_rules.yaml](config/learned_rules.yaml),
   with its evidence and its whole history in
   [learn/ledger.json](learn/ledger.json).

On the development seeds that produces:

| Rule | What it says | Outcome |
| --- | --- | --- |
| `L-OUT-INTEREST` | money described as savings interest has never been a settlement | **promoted** after 3 clean runs, 9 cases closed |
| `L-OUT-ACME` | the same, for a wholesaler's name | still in shadow: 2 clean runs |
| `L-BANK-PREFIX-12` | match on a partial UTR plus the amount | **retired**: three clean runs and not one case closed |

The retired rule is a real result about the hand-written ones: Tier 1
already reads a squashed UTR and Tier 2 already matches on amount and
date, so there was nothing left for it to close.

A learned label is not a match. `OUTSIDE_RAZORPAY` says *no settlement in
this batch can account for this credit, and money with this description
has never been a settlement in any batch we have seen.* The second half is
history, which the verifier cannot check - so it checks the half it can,
from the facts: no settlement's UTR is readable on the line, and no
settlement's own formula adds up to the amount. The history goes into the
exception for a person to weigh. On the reporting seeds that turned 6 of
the 12 honest unknowns into answers, and the scorer checks that not one
labelled credit was really a settlement.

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

Two backends give the same answers. The default is an exact depth-first
search bounded by a **node budget**, not a clock: the same batch once
scored 100% on an idle machine and 97.78% on a busy one, because a solve
that ran out of seconds came back "timed out" instead of with its answer,
and a number that moves with the load is not worth publishing. OR-Tools
CP-SAT is still there behind `CLOSEPROOF_SOLVER=cpsat`, and a property
test holds the two to the same verdict.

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

### The gap detective

A certified match says the money arrived. It does not say why the shop
expected more. The detective answers that, in four steps:

1. **Frame the case.** For one bank credit: what did the books expect?
   The orders behind the payments in the batch, less the fees and GST
   deducted. The difference against the credit is the gap.
2. **Gather candidates.** Eleven small modules, one per reason code, read
   the rows and offer exact reasons. Every amount comes from a row.
3. **Solve.** Which candidates add up to the gap, to the paisa - and only
   if no other set also does. Two stories that both fit exactly make the
   case ambiguous, and both are shown.
4. **Prove it.** The explanation goes to the verifier as a certificate
   like any other, with terms that carry no amounts. A refused
   explanation is not an explanation: the gap goes back to being an
   honest unknown, with the check that failed.

The design document asks for the smallest set of reasons. Building it
showed that "smallest" and "unique" pull against each other - one refund
can explain the same gap as an adjustment plus a partial refund - and
uniqueness has to win, because the alternative is guessing. That is
written up in [DECISIONS.md](DECISIONS.md).

### The one paisa a certificate may not prove

A rounding difference has no row to point at. Rather than widen the
arithmetic with a tolerance, a certificate may declare a **residual**:
at most one paisa, only when `ROUNDING` is cited as a reason, and the
verifier checks the claim rather than taking it. Nothing else in
CloseProof may ever be off by anything.

That is what turns a batch one paisa short into a certified match with a
reported rounding exception, and the journal entry gets its own rounding
line - never a silent adjustment.

### Where the LLM is, and what it may do

`detective/llm.py` is the only place a model is called, and it may do
exactly one thing: suggest better wording for a reason code, as a
sentence template with placeholders such as `{amount}` and `{rows}`.
Every answer is checked before it is used, and a template containing a
single digit is thrown away. Code fills in every number.

The default provider is `none`: the hand-written templates are used, no
call is made, and the pipeline has no dependency on a model being
reachable. Set `CLOSEPROOF_LLM=anthropic` with `ANTHROPIC_API_KEY` to
turn it on; temperature is zero and answers are cached on disk, so a run
repeats. Every call is written to the audit log with what was accepted
and what was rejected and why.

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
verifier/         the gate: six checks, and a check per reason code
detective/        the gap detective
  case.py         one gap: the books, the bank, the rows in between
  view.py         the questions a leak module needs to ask the facts
  leaks/          one file per reason code: exact candidates only
  solver.py       which candidates add up to the gap, if only one set does
  wording.py      the sentences, with the numbers left out
  llm.py          the only place a model is called, and all it may do
  detective.py    frame, gather, solve, prove
outputs/          exception queue, journal drafts, run report
learn/            the rule learner: observe, propose, backtest, shadow
  observe.py      what past batches actually contained
  propose.py      candidates, as data, in the rule schema
  backtest.py     try one on a past batch; the verifier judges
  ledger.py       every candidate's history, in the repo
  classify.py     using a promoted pattern on a live batch
  ledger.json     what has been learned so far, and why
eval/             scoring against the answer key
  score.py        one system, against the answer keys
  baselines.py    every system, on the same data, one table
  llm_only.py     the baseline CloseProof argues against
  tamper.py       what the gate catches when a file changes
  trapset.py      the decoys, scored on their own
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
tests/            251 tests, including the invariant, determinism,
                  property-based attacks on the verifier, and both
                  subset-sum backends held to the same answers
```

## Limits we state openly

- A credit whose UTR is unreadable, whose amount is not unique in the
  date window, and whose lines cannot be rebuilt by a unique subset sum
  is left unmatched on purpose.
- A one-paisa difference is matched only when it is **declared** as a
  rounding residual and the pairing is unique in both directions.
  Everything else in CloseProof is exact to the paisa.
- A gap that two different sets of reasons explain exactly is reported as
  ambiguous, with both sets. We would rather hand a person a choice than
  make it for them.
- A problem inside a batch whose credit was never matched is not
  diagnosed: there is no gap to explain until the credit is found. That
  is where the 14 misses on hard difficulty are.
- The LLM only rewords. It does not read the files, choose a match or
  produce a number, and with no provider configured it is not called at
  all - which is how every number on this page was produced.
- The `llm_only` row of the baselines table has never been run here: no
  API key. The runner exists and the row stays empty until someone with
  a key runs it.
- With the verifier switched off, our own data produces no wrong match.
  The gate's value shows up when the files change underneath it, which
  `make tamper` measures, and in the property-based attacks.

## Honest reporting

We develop on seeds 1-10 and report on seeds 100-104, so nothing is tuned
on the seeds we publish. The generator itself is public, so anyone can
make harder data and try to break us.
