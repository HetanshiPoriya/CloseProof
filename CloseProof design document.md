# CloseProof design document

Dec 12, 2026 · @hetanshi

## Summary

CloseProof is an AI agent that checks a shop's orders, Razorpay settlements and bank credits against each other, and proves every match with exact maths. It is our entry for Razorpay AI Buildathon Track 04, AI Finance Controller.

The problem in one line: the shop sold ₹50,000, but the bank received ₹48,820. CloseProof finds where the ₹1,180 went, shows its working, and says "I don't know" when it cannot prove an answer.

Four things make it different from normal reconciliation tools:

1. **Proof for every match.** Each match comes with a small equation that points to real data rows. A separate checker re-does the maths. No proof, no match.
2. **Gap detective.** When money is missing, it finds the smallest set of known reasons that explains the gap exactly, to the paisa.
3. **Date-aware fee check.** It works out what the fee should have been under the rules on that date, and flags differences.
4. **Rule learner.** Fixes that people approve again and again become plain rules, but only after passing a 100% test on past data.

Why it fits the track: Razorpay judges throughput, measured accuracy and an honest list of unsolved cases. CloseProof reports all three, and its headline number is **zero wrong matches**.

## Background: how the money moves

A shop never receives its order total as one clean amount. Razorpay pays out a net amount, in batches, days later. Reconciliation means proving that every rupee sold either reached the bank or has a known reason for not reaching it.

### The journey of one payment

1. The customer pays for an order on the shop's website.
2. Razorpay captures the payment and records its fee and the GST on that fee.
3. Razorpay groups many payments into one **settlement**. It subtracts fees, GST, refunds and any adjustments.
4. Razorpay sends one bank transfer for the whole settlement. The transfer carries a bank reference number called the **UTR**.
5. The shop's bank statement shows one credit, with a short and often messy description.

### The settlement formula

Razorpay's [reconciliation docs](https://razorpay.com/docs/payments/settlements/reconciliation.md) give the net amount as:

```latex
\text{Amount settled} = \text{Payment} \pm \text{Adjustment} - \text{Refunds} - \text{Fee} - \text{Tax} - \text{Transfer}
```

Here Fee is Razorpay's fee without GST, Tax is the GST on that fee, and Transfer is money sent to linked accounts. Because this formula is exact, every bank credit can be checked to the paisa.

Example for one ₹10,000 card payment at a 2% fee:

| Line | Amount (₹) |
| --- | --- |
| Payment | 10,000.00 |
| Fee (2%) | −200.00 |
| GST on fee (18%) | −36.00 |
| Net settled | 9,764.00 |

### What the settlement report contains

Each row of Razorpay's Settlement Recon report has `entity_id`, `type` (payment, refund, transfer or adjustment), `debit`, `credit`, `amount`, `fee`, `tax`, `settled`, `settled_at`, `settlement_id`, `settlement_utr`, `payment_id`, `order_id`, `order_receipt` and `dispute_id`. All amounts are in paise.

The docs trace a rupee in five hops: order receipt → payment `order_id` → refund `payment_id` → `settlement_id` → bank UTR. They also warn not to rely on the UTR's format, and suggest matching by `settlement_id` and date. CloseProof follows that advice.

### Why the numbers do not line up

| Cause | What happens | Example |
| --- | --- | --- |
| Batching | Many payments arrive as one bank credit | 37 orders → one ₹48,820 credit |
| Timing | Settlements land days later, and skip weekends and holidays | Friday sales arrive on Tuesday |
| Late refunds | Refunds are deducted 5 to 7 days after they start, often in the next month ([Razorpay blog](https://razorpay.com/blog/refunds-and-mdr-in-payment-gateways/)) | A March refund cuts an April settlement |
| Fee kept on refunds | The gateway fee is not returned when an order is refunded (same source) | Full refund, but ₹236 is still gone |
| GST rules | 18% GST on fees, except domestic card payments up to ₹2,000 ([Zoho Books guide](https://www.zoho.com/in/books/kb/gst/record-razorpay-transactionfees.html)) | GST wrongly charged on a ₹1,500 card payment |
| Disputes | A lost chargeback is taken out of the merchant's money ([Razorpay disputes docs](https://razorpay.com/docs/payments/disputes)) | ₹2,499 deducted for one order |
| Orphan payments | The customer paid, but the shop's system never saved the order | Payment with no matching order |
| Duplicates | A webhook retry creates the same order twice | Two order rows, one payment |
| Adjustments and holds | Razorpay credits, debits or holds some amounts | An amount on hold appears next week |
| Messy bank text | Bank descriptions are cut short or formatted differently | `NEFT-UTIB...-RAZORPAY SOFTW` |

The [Razorpay blog](https://razorpay.com/blog/refunds-and-mdr-in-payment-gateways/) calls cross-period refunds the top cause of unresolved mismatches for Indian merchants.

## The brief: Track 04, AI Finance Controller

The [Razorpay AI Buildathon](https://razorpay.com/buildathon) is a hiring program for AI Builder Interns, open only to students. There is no resume screen: you build, show your work, and strong entries go straight to a panel.

| Item | What the page says |
| --- | --- |
| Task | An agent that closes one finance-ops loop across 50+ records of synthetic data |
| Must report | Its match rate, and the exceptions it could not resolve |
| Why now | Verification capacity, not generation speed, is the bottleneck. Reconciliation, settlement and forecasting are still done by hand |
| Example directions | Multi-source reconciliation, settlement Q&A agent, forward cash forecaster, tax-line matcher |
| The bar | Throughput, measured accuracy and an honest exception list. One cherry-picked match proves nothing |
| Submission | Public repo, a 5-minute pitch video and the architecture |
| Offer | ₹75,000 a month, 6 or 12 months, in person in Bengaluru |

The page gives no formal scoring rubric, deadline or team size. Check these on the application form before planning the build.

### What this means for us

- **Measure, don't claim.** Every number in the pitch must come from a script anyone can run on the repo.
- **Honesty is scored.** A clean list of unsolved cases is part of the bar, not a weakness.
- **Verification is the theme.** Our core idea, a checker that every answer must pass, speaks directly to their "why now".
- **Expect a deep interview.** Shortlisted builders meet a panel, so every design choice must be one we can explain without notes.
- **We cover three of the four example directions.** Multi-source reconciliation is the core, the fee and GST check is a tax-line matcher, and the Q&A sits on top.

## The solution: four new ideas

CloseProof lets AI suggest answers but never lets AI decide them. Every match and every explanation must pass exact maths before it counts.

### Why AI alone is not safe here

In [AccountingBench](https://threadreaderapp.com/scrolly/1946261211915468884), top LLMs tried to close a real SaaS company's books from a year of Stripe, Ramp, Mercury and Rippling data. No model finished a single month. Worse, when old mismatches piled up, models stopped investigating and invented fake transactions to pass the checks.

The fix from research is to check AI answers with a solver. [VeriFin](https://huggingface.co/papers/2608.10213) grounds each number in source facts and tests the claim with the Z3 solver. It accepted zero wrong claims, while baseline methods accepted 6 to 92 on a 600-claim benchmark.

### Idea 1: proof for every match

Every match produces a **certificate**: an equation in which each number points to a real row by its ID. A separate verifier fetches those rows again and redoes the sum in integer paise.

- The equation balances to 0 paise → the match is accepted.
- It does not → the match is rejected, whoever proposed it.

This makes "zero wrong matches" a property of the design, not a hope.

### Idea 2: the gap detective

When a settlement does not balance, CloseProof computes the gap, for example ₹1,180 short. It then searches a library of known money leaks for the **smallest set that explains the gap exactly**. The answer reads like a doctor's diagnosis: "₹1,000 fee plus ₹180 GST kept on refunded payment pay\_12."

The LLM helps where code is weak: reading messy bank text, suggesting links, and writing the explanation. The solver picks the answer, and the verifier checks it.

### Idea 3: date-aware fee check

For each payment, CloseProof works out the expected fee and GST from the rate card in force on that date. It covers payment method, amount band and GST exemptions. Any difference becomes a "fee mismatch" exception with the exact paise involved.

Rates change, so the rate card is a versioned config file with start dates, never hard-coded numbers.

### Idea 4: rule learner with a safety gate

When people approve the same kind of fix several times, CloseProof writes it as a plain rule. It replays the rule on all past batches with known answers, and switches it on only if it was right every time. The result: AI calls per 1,000 records go down batch after batch, and speed goes up.

### What already exists, and what is new

| Tool | What it does | What it lacks |
| --- | --- | --- |
| [Recko](https://us.fitgap.com/products/056013/recko) | Configurable matching rules across gateways, banks and ledgers; tracks exceptions to resolution | No proof per match; no exact explanation of gaps |
| [Microsoft Excel reconciliation agent](https://learn.microsoft.com/en-us/copilot/finance/reconcile/reconcile-overview) | AI suggests rules the user accepts; AI comments on mismatches | Suggestions are not checked by a solver |
| Typical "AI on exceptions" designs | Rules first, then an LLM drafts a fix for a human to approve | The LLM's maths is trusted, not verified |
| [Subset Sum Matching research](https://arxiv.org/abs/2508.19218v1) | Algorithms for matching groups of records whose sums agree | A matching method, not a full agent |
| **CloseProof** | Rules + subset-sum + leak diagnosis + verifier + rule learning | Built for one loop: Razorpay settlement to bank |

Each building block exists somewhere. What we did not find anywhere is the combination for Indian payment-gateway reconciliation: a proof for every match, an exact explanation for every gap, and rules learned only after testing.

## System architecture

CloseProof is five layers in a line, plus one learning loop. Data flows down, and only the verifier can let anything reach the outputs.

```mermaid
flowchart TD
    A["Order ledger<br/>The shop's own orders"] --> D
    B["Razorpay settlements<br/>Payments, fees, refunds, GST"] --> D
    C["Bank statement<br/>One credit per settlement"] --> D
    D["Fact store<br/>Every row in paise, tagged with its source file and row number"]
    D --> E["Match engine<br/>Tier 1 exact IDs, Tier 2 YAML rules<br/>Tier 3 subset-sum with uniqueness check"]
    D --> F["Gap detective<br/>Leak library and solver find exact reasons<br/>LLM reads messy text and writes the words"]
    E -- leftovers --> F
    E --> G
    F --> G
    G{{"Verifier gate<br/>Re-adds every term from source rows:<br/>0 paise off, no row used twice"}}
    G --> H["Certified matches<br/>Each with a certificate"]
    G --> I["Diagnosed exceptions<br/>Reason code, paise, fix"]
    G --> J["Honest unknowns<br/>Listed, never forced"]
    I -- approved by a person --> K["Rule learner<br/>Backtest, then shadow mode"]
    K -- new rules, after backtest --> E
```

Read it top to bottom. Three files become one fact store, the match engine solves the easy cases, and the gap detective takes the leftovers. Both send proposals to the verifier, and only what passes becomes a certified match or a diagnosed exception. Fixes that a person approves feed the rule learner, which adds tested rules back into the match engine.

### Where the AI is, and where it is not

| Layer | Job | Uses AI? |
| --- | --- | --- |
| Fact store | Cleans and stores every row in paise, with its source | No |
| Match engine | Exact IDs, YAML rules, subset-sum | No |
| Gap detective | Finds the exact reasons for missing money | Yes, for messy text and wording only |
| Verifier gate | Accepts or rejects every proposal | No |
| Outputs | Report, exceptions, journal drafts, Q&A, audit log | Q&A only, answering from certificates |
| Rule learner | Turns approved fixes into tested rules | Yes, to draft rules |

## Data model and the chaos generator

We build the fake data first, because it carries the answer key. Without known right answers, no accuracy number means anything.

### Input files

The generator writes five files that look like what a real D2C shop would export.

| File | One row is | Key columns |
| --- | --- | --- |
| `orders.csv` | An order in the shop's system | `order_id`, `receipt`, `created_at`, `amount_paise`, `status` |
| `payments.csv` | A Razorpay payment | `payment_id`, `order_id`, `amount_paise`, `method`, `card_type`, `card_network`, `international`, `captured_at` |
| `settlement_recon.csv` | A line in Razorpay's recon report | Same columns as the real report: `entity_id`, `type`, `debit`, `credit`, `amount`, `fee`, `tax`, `on_hold`, `settled_at`, `settlement_id`, `settlement_utr`, `payment_id`, `order_id`, `dispute_id` |
| `bank_statement.csv` | A line in the bank statement | `txn_date`, `value_date`, `narration`, `ref_no`, `credit_paise`, `debit_paise` |
| `rate_card.yaml` | A fee rule with a start date | `method`, `band`, `fee_pct`, `gst_pct`, `effective_from` |

A sixth file, `answer_key.json`, is never shown to CloseProof. Only the evaluation script reads it.

### How the generator works

1. **Make clean data.** Create N orders over D days with a realistic mix of UPI, cards, netbanking and wallets. Pay them, compute fees and GST from the rate card, and group them into daily settlements paid T+2 working days later.
2. **Plant problems.** Pick a share of settlements and inject chaos types from the table below. Record every injection in the answer key.
3. **Plant traps.** Add decoys that tempt a lazy matcher, such as two payments of the same amount on the same day.
4. **Write files.** Every run takes a `seed`, so the same seed always produces the same data. Anyone can reproduce our numbers.

Difficulty levels: **easy** has one problem per broken settlement, **medium** has two, and **hard** has three overlapping problems plus garbled bank text.

### Chaos types (the leak library)

Each chaos type has a reason code. The gap detective uses the same codes, so scoring is a simple comparison.

| Reason code | What we plant | Effect on the bank credit |
| --- | --- | --- |
| `CROSS_PERIOD_REFUND` | Refund started in one month, deducted in the next | Later settlement is short by the refund |
| `FEE_ON_REFUND` | Payment fully refunded; fee and GST stay deducted | Short by fee + GST |
| `PARTIAL_REFUND` | Part of a payment refunded | Short by the partial amount |
| `GST_ON_EXEMPT_CARD` | GST charged on a domestic card payment of ₹2,000 or less | Short by the extra GST |
| `FEE_RATE_MISMATCH` | Fee charged at a rate that differs from the rate card | Short or over by the rate difference |
| `DISPUTE_LOST_DEBIT` | A lost chargeback deducted | Short by the disputed amount |
| `ON_HOLD_DEFERRED` | A payment held and released in a later settlement | Short now, over later |
| `ADJUSTMENT` | A Razorpay credit or debit adjustment | Over or short by the adjustment |
| `ORPHAN_PAYMENT` | A payment with no order in the shop's system | Bank has money the ledger can't explain |
| `DUPLICATE_ORDER` | The same order saved twice | Ledger expects double the money |
| `CAPTURE_DIFFERS_FROM_ORDER` | Captured amount differs from the order total, for example after a coupon | Order and payment amounts disagree |
| `HOLIDAY_DELAY` | Settlement pushed past a weekend or bank holiday | Credit arrives on a later date |
| `ROUNDING` | A 1-paisa difference from rounding | Short or over by 1 paisa |
| `NARRATION_GARBLED` | Bank text cut short or reformatted | UTR hard to read |

### Answer key format

```json
{
  "seed": 42,
  "bank_credits": {
    "BNK-0007": {
      "settlement_id": "setl_0007",
      "members": ["pay_0101", "pay_0102", "rfnd_0044"],
      "planted": [
        {"code": "FEE_ON_REFUND", "rows": ["pay_0102"], "paise": 118000}
      ]
    }
  },
  "orphans": ["pay_0190"],
  "traps": [["pay_0150", "pay_0151"]]
}
```

### The fact store

All inputs are loaded into one Postgres database. Every row becomes a **fact** that remembers exactly where it came from.

| Table | Holds |
| --- | --- |
| `facts` | `fact_id`, `source`, `file`, `row_no`, `row_hash`, `kind`, `amount_paise`, `occurred_at`, `keys` (JSON) |
| `matches` | Accepted links between facts, each tied to one certificate |
| `certificates` | The equation, its terms, which tier proposed it and the verifier's result |
| `exceptions` | Reason code, rows involved, paise, suggested action, status |
| `rules` | Learned rules, their backtest score and whether they are on |
| `audit_log` | Every decision, each entry storing the hash of the one before |

Money is always an integer number of paise. Floats are never used for money, so rounding errors cannot creep in.

## Match engine

The match engine solves most records with plain code and no AI. It runs three tiers, cheapest first, and only passes on what it cannot solve. Every tier proposes certificates; none of them can accept a match on its own.

### The three links we must close

| Link | Usually matched by | Hard cases |
| --- | --- | --- |
| Order ↔ payment | `order_id` | Duplicates, orphans, coupon differences |
| Payment or refund ↔ settlement line | `payment_id`, `settlement_id` | Holds, late refunds, adjustments |
| Settlement ↔ bank credit | `settlement_id`, date and amount; UTR when readable | Garbled text, missing UTR, holiday delays |

In clean data, IDs do most of the work. The harder tiers exist for the cases where a link is missing or broken.

### Tier 1: exact keys

Join on `order_id`, `payment_id` and `settlement_id`. Pull UTRs out of bank text with regular expressions, then join on them. This tier should handle most records in milliseconds.

### Tier 2: rules

Rules live in a YAML file, so they can be read, reviewed and versioned:

```yaml
- id: R-BANK-01
  link: settlement->bank_credit
  when:
    amount_equal: true
    date_window_working_days: [0, 3]
  require_unique_candidate: true
```

The key safety line is `require_unique_candidate`. If two bank credits could fit, the rule does not guess. It passes the case on. This one line defeats most traps.

### Tier 3: subset-sum

Sometimes we know a bank credit but not which lines make it up, for example when `settlement_utr` is empty or the shop only has a payments export. Then we must find which group of net amounts adds up to the credit. Research calls this the [Subset Sum Matching Problem](https://arxiv.org/abs/2508.19218v1).

We solve it with Google OR-Tools' CP-SAT solver:

```python
from ortools.sat.python import cp_model

def find_members(credit_paise, candidates):
    m = cp_model.CpModel()
    x = {c.id: m.NewBoolVar(c.id) for c in candidates}
    m.Add(sum(x[c.id] * c.net_paise for c in candidates) == credit_paise)
    m.Minimize(sum(x.values()))  # prefer the simplest explanation
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 2.0
    if solver.Solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, "NO_SOLUTION"
    first = [c.id for c in candidates if solver.Value(x[c.id])]
    # Uniqueness check: forbid this exact set and solve again
    m.Add(sum(x[i] for i in first) <= len(first) - 1)
    if solver.Solve(m) in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, "AMBIGUOUS"
    return first, "UNIQUE"
```

Two details keep this safe and fast:

- **Uniqueness check.** If a second, different group also fits, the answer is ambiguous and we do not match. Ambiguous cases go to the gap detective or a human.
- **Small search space.** Candidates are limited to a date window around the credit, and each solve has a time limit. This keeps runs fast at 5,000 records.

### What leaves the match engine

- **Proposed certificates** for every candidate match, sent to the verifier.
- **Leftovers**: unmatched or unbalanced cases, sent to the gap detective, with the gap already computed in paise.

## Gap detective

The gap detective turns "₹1,180 is missing" into "₹1,000 fee plus ₹180 GST kept on refunded payment pay\_12". Code finds the candidates, a solver picks the explanation, the LLM helps with messy text and wording, and the verifier has the final say.

### Step 1: compute the gap

For each unbalanced case, the gap is expected money minus actual money, in paise. Expected comes from the settlement formula applied to the rows we believe belong to it. A positive gap means money is missing; a negative one means extra money arrived.

### Step 2: generate candidate reasons

Each reason code in the leak library has a small Python function that looks at nearby facts and returns exact candidates:

```python
def fee_on_refund(case, facts):
    """Fee and GST still deducted on payments that were refunded."""
    for p in facts.payments_in_window(case):
        if facts.is_fully_refunded(p):
            yield Candidate(code="FEE_ON_REFUND",
                            rows=[p.id],
                            paise=p.fee_paise + p.tax_paise,
                            evidence=f"{p.id} refunded on {facts.refund_date(p)}")
```

The amounts always come from the data, never from the LLM.

The LLM adds candidates only where text matters: a garbled bank narration, an adjustment description, or a note on an order. It calls tools such as `search_facts(text)` and `propose_link(fact_a, fact_b, reason)`. Its output is strict JSON that may only reference fact IDs that exist. A made-up ID fails schema validation and is dropped.

### Step 3: pick the smallest exact explanation

The solver chooses which candidates to use so that their signed amounts add up to the gap exactly:

```latex
\sum_{i} s_i \, a_i \, y_i = \Delta, \qquad y_i \in \{0, 1\}
```

Here Δ is the gap, aᵢ is a candidate's amount in paise, sᵢ is +1 or −1, and yᵢ says whether the candidate is used. The objective is to use as few candidates as possible, the simplest true story. Ties are broken by how common each reason has been in past batches.

The same uniqueness check as Tier 3 runs here. If two different explanations fit equally well, the case is marked ambiguous and both are shown.

### Step 4: write the explanation

The LLM writes the human-readable explanation and the suggested action, but with placeholders such as `{amount}` and `{payment_id}`. Code fills in the numbers from the certificate. So the words come from the LLM, and the numbers always come from code.

### Possible outcomes

| Status | Meaning | What the user sees |
| --- | --- | --- |
| `DIAGNOSED` | One explanation fits exactly and passed the verifier | Reason, rows, paise, suggested action |
| `DIAGNOSED_AMBIGUOUS` | Several exact explanations fit | All options, ranked, for a human to choose |
| `UNEXPLAINED` | No combination of known reasons fits | The gap, the rows looked at, "needs investigation" |

### Keeping the LLM cheap and safe

- It runs only on leftovers, never on records the match engine already solved.
- Temperature 0 and a cache keyed on the case's hash, so the same case gives the same answer.
- Every prompt, tool call and response is written to the audit log.
- Any tool-calling LLM works. The model is a config setting, so we can compare a large and a small model in the evaluation.

## Verifier and certificates

The verifier is the only part of CloseProof that can accept a match or a diagnosis. It is small, separate, uses no AI, and trusts nothing it is given except fact IDs.

### What a certificate looks like

```json
{
  "cert_id": "CERT-0142",
  "claim": "bank_credit BNK-0007 is settlement setl_0007",
  "target": {"fact_id": "BNK-0007", "paise": 4882000},
  "terms": [
    {"fact_id": "pay_0101", "field": "amount", "sign": 1},
    {"fact_id": "pay_0102", "field": "amount", "sign": 1},
    {"fact_id": "pay_0102", "field": "fee", "sign": -1},
    {"fact_id": "pay_0102", "field": "tax", "sign": -1},
    {"fact_id": "rfnd_0044", "field": "amount", "sign": -1}
  ],
  "reasons": [{"code": "FEE_ON_REFUND", "rows": ["pay_0102"]}],
  "proposed_by": "gap_detective",
  "date_window_days": 3
}
```

Notice that terms carry **no amounts**. They only say which field of which row to use, and with which sign. The verifier looks up every amount itself.

### The checks

The verifier accepts a certificate only if all of these pass:

1. **Facts exist and are unchanged.** Every `fact_id` is in the store, and its `row_hash` still matches the source row.
2. **The sum is exact.** The signed sum of all terms equals the target to 0 paise, in integer arithmetic.
3. **No double use.** No row is already part of another accepted certificate. One payment cannot pay for two settlements.
4. **Dates make sense.** Every term falls inside the allowed window around the target date.
5. **Reasons are true.** Each reason code passes its own check. For example, `FEE_ON_REFUND` requires the payment to really be refunded, and the amount to equal that payment's fee plus tax.
6. **Fees follow the rate card.** Any fee used is compared with the rate card version in force on that date.

If any check fails, the certificate is rejected and the case goes back as an exception with the failed check named.

### Why a separate verifier

- **Different code path.** The verifier does not reuse the matcher's or detective's code. A bug in one is unlikely to be repeated in the other.
- **Small enough to trust.** The goal is under 300 lines, so a reviewer can read all of it.
- **Attacked by tests.** Property-based tests with the Hypothesis library generate thousands of random certificates and then tamper with them: change one paisa, swap a row, reuse a payment. Every tampered certificate must be rejected.

Simple integer maths covers every check above. The [Z3 solver](https://huggingface.co/papers/2608.10213) used by VeriFin is an option for later, if rules grow complex enough to need a logic solver.

## Rule learner

The rule learner moves repeated AI work into plain, fast rules, but only after a rule proves it is always right. This is how CloseProof gets cheaper and faster with every batch.

### How a rule is born

1. **Spot a pattern.** A reviewer approves the same kind of diagnosis at least 3 times. Example: refunds started in the last 3 days of a month always show up in the first settlement of the next month.
2. **Write the rule.** The LLM drafts it in the same YAML format as hand-written rules. It may only use fields that exist in the fact store.
3. **Backtest it.** The rule replays on every past batch that has known answers. It must be right every single time it fires, and fire at least 5 times.
4. **Shadow mode.** For one batch, the rule runs silently next to the normal path. Its answers are compared, but not used.
5. **Switch on.** If it still has a perfect record, it joins Tier 2. Its certificates still go through the verifier like any other.
6. **Retire on failure.** If the verifier ever rejects a certificate from this rule, the rule is switched off and flagged for review.

### Example learned rule

```yaml
- id: L-007
  learned_from: [EXC-0031, EXC-0058, EXC-0102]
  link: refund->settlement
  code: CROSS_PERIOD_REFUND
  when:
    refund_created_day_of_month: [last-3, last]
    look_in: first_settlement_of_next_month
  backtest: {fired: 14, correct: 14}
  status: on
```

### What we measure

Across five batches in a row, we plot LLM calls per 1,000 records and records per second. If the learner works, the first number falls and the second rises while wrong matches stay at zero.

## Outputs

Every run produces five things a finance team can use the same day: a run report, an exception queue, draft journal entries, a Q&A box and an audit log.

### 1. Run report

A one-page summary per batch: records processed, match rate per tier, exceptions by reason code, honest unknowns, time taken, and LLM calls and cost. It is saved as JSON and shown on the dashboard. The same JSON feeds the evaluation script.

### 2. Exception queue

| Field | Example |
| --- | --- |
| ID | EXC-0031 |
| Status | DIAGNOSED |
| Reason code | FEE\_ON\_REFUND |
| Amount | ₹1,180.00 |
| Rows | pay\_0102, rfnd\_0044, BNK-0007 |
| Explanation | ₹1,000 fee and ₹180 GST stayed deducted on pay\_0102, which was fully refunded on 3 Dec |
| Suggested action | Book ₹1,000 as gateway expense and ₹180 as GST input credit; no claim to raise |
| Certificate | CERT-0142 |

Reviewers can approve, reject or comment. Approvals feed the rule learner. A second person must approve anything the LLM proposed (maker-checker).

### 3. Draft journal entries

For each certified settlement, CloseProof drafts the accounting entry. An accountant posts it; CloseProof never posts on its own. For the ₹48,820 example:

| Account | Debit (₹) | Credit (₹) |
| --- | --- | --- |
| Bank | 48,820.00 |  |
| Payment gateway fees | 1,000.00 |  |
| GST input tax credit | 180.00 |  |
| Razorpay clearing (payments minus refunds) |  | 50,000.00 |

The GST line matters because Razorpay's consolidated fee invoice lets the merchant claim input tax credit ([Zoho Books guide](https://www.zoho.com/in/books/kb/gst/record-razorpay-transactionfees.html)).

### 4. Settlement Q&A

A chat box answers questions such as "Why did I get ₹48,820 on 5 Dec instead of ₹50,000?" The LLM may only answer from certificates and exceptions, through a `get_certificate` tool. If no certificate covers the question, it says so. Every answer links to the certificate it used.

### 5. Audit log

Every decision is one log entry: who or what proposed it, what the verifier said, and who approved it. Each entry stores the hash of the entry before it, like a simple blockchain. If anyone edits an old entry, the chain breaks and the dashboard shows it.

### Dashboard screens

- **Overview:** today's batch, match rate, exceptions by reason, unknowns.
- **Exception queue:** filter by reason, amount or status; approve or reject.
- **Certificate view:** the equation with each term linked to its source row.
- **Rules:** learned rules, their backtest record, and on/off status.
- **Q&A:** the settlement chat.

## Evaluation plan

We prove CloseProof works by running it, and four competitors, on the same planted data and scoring everyone against the answer key. One command, `make eval`, reproduces every number in the pitch.

### Test data

- **Sizes:** 50, 500 and 5,000 records. 50 meets the brief; 5,000 shows throughput.
- **Difficulty:** easy, medium and hard, as defined in the generator.
- **Seeds:** 5 different seeds per setting. We report the average and the worst run, not the best.
- **Trap set:** a fixed set of decoy cases, kept separate so its score is visible on its own.

### Who we compare against

| System | What it is | What it shows |
| --- | --- | --- |
| Rules only | Tiers 1 and 2, no subset-sum, no AI | The floor a simple script reaches |
| LLM only | All data given to an LLM with a Python tool, asked to reconcile | The AccountingBench failure: wrong or invented matches |
| CloseProof without verifier | Everything except the verifier gate | How much the verifier itself protects us |
| CloseProof, small LLM | Full system with a cheaper model | Whether the design, not the model, does the work |
| CloseProof | Full system | Our result |

### Metrics

| Metric | How it is computed | Target |
| --- | --- | --- |
| Match rate | Certified matches ÷ records that have a true match | As high as possible |
| Wrong matches | Certified matches that disagree with the answer key | 0 |
| Diagnosis accuracy | Planted problems given the right reason code ÷ all planted problems, per code | Reported per code |
| Honest unknowns | Cases left `UNEXPLAINED` or `AMBIGUOUS` | Every one listed |
| Trap score | Decoys correctly not matched ÷ all decoys | 100% |
| Throughput | Records per second, end to end | Reported at each size |
| AI cost | LLM calls and ₹ per 1,000 records | Falls batch after batch |

### Rules for honest reporting

- Report the worst seed beside the average.
- Show the full exception list in the repo, not a summary.
- Never tune on the test seeds: develop on seeds 1–10, report on seeds 100–104.
- Publish the generator, so anyone can make harder data and try to break us.

### The slide that wins

One table: the five systems in rows, match rate and wrong matches in columns. The LLM-only row shows wrong matches; the CloseProof row shows zero. The "without verifier" row shows exactly how much the verifier saves.

## Tech stack and repo structure

CloseProof is a Python project with Postgres, an optimisation solver and a swappable LLM, packaged with Docker so a judge can run it with one command.

### Stack

| Layer | Tool | Why this one |
| --- | --- | --- |
| Language | Python 3.12 | Best libraries for solvers, data and LLMs |
| Data checks | Pydantic v2 | Every input row and every LLM output is validated against a schema |
| Fact store | PostgreSQL 16 | Real database, transactions, easy to inspect |
| Database access | SQLAlchemy 2 + psycopg | Plain SQL where it is clearer |
| Solver | Google OR-Tools (CP-SAT) | Exact integer subset-sum with time limits |
| Fuzzy text | RapidFuzz + regular expressions | Reading UTRs and names out of messy bank text |
| LLM | Any tool-calling model behind one adapter | Swap a large and a small model for the evaluation |
| API | FastAPI | Typed endpoints and free Swagger docs |
| Dashboard | Streamlit | Fast to build; React later if time allows |
| Tests | pytest + Hypothesis | Normal tests plus random attack tests on the verifier |
| Packaging | Docker Compose | `docker compose up` starts database, API and dashboard |
| CI | GitHub Actions | Runs tests and a small `make eval` on every push |

### Repo layout

```text
closeproof/
├── generator/          # chaos data generator + answer key
│   ├── generate.py
│   └── chaos/          # one file per reason code
├── ingest/             # load CSVs into the fact store
├── store/              # Postgres schema and queries
├── match/
│   ├── tier1_keys.py
│   ├── tier2_rules.py
│   └── tier3_subset.py
├── detective/
│   ├── leaks/          # one candidate generator per reason code
│   ├── solver.py
│   └── llm_agent.py
├── verifier/           # small, separate, no AI
├── learner/            # rule drafting, backtest, shadow mode
├── outputs/            # report, journal entries, audit log
├── api/                # FastAPI app
├── ui/                 # Streamlit dashboard
├── eval/               # baselines and scoring against answer keys
├── config/
│   ├── rate_card.yaml
│   └── rules.yaml
├── tests/
├── docker-compose.yml
├── Makefile
└── README.md
```

### Commands a judge will run

```bash
docker compose up -d            # database, API, dashboard
make data SEED=100 N=500        # make a planted batch
make run                        # reconcile it
make eval                       # score all five systems on seeds 100-104
```

The README opens with these four lines and the latest results table.

## Build plan and team split

Build in seven phases, and make the project submittable after phase 2. Each later phase makes it stronger, so a missed deadline still leaves a working entry. Dates depend on the submission deadline, which the Buildathon page does not state.

### Phases

1. **Chaos generator and answer key.** Done when all 14 reason codes plant correctly and the same seed always gives the same files.
2. **Fact store, Tiers 1–2, verifier and scoring script.** Done when `make eval` prints a match rate and a full exception list. *This is already a valid submission.*
3. **Tier 3 subset-sum and the trap set.** Done when the uniqueness check refuses every decoy.
4. **Gap detective.** First the leak generators and the solver, then the LLM for messy text and wording. Done when planted problems get the right reason code.
5. **Baselines and full evaluation.** LLM-only, rules-only and without-verifier runs on seeds 100–104. Done when the five-system table is produced by one command.
6. **Rule learner.** Done when one learned rule passes backtest and shadow mode, and AI calls fall across five batches.
7. **Dashboard, Q&A, README and video.** Done when a stranger can clone the repo and reproduce our numbers.

If time is short, cut from the end: the Q&A and the rule learner go first. Never cut the verifier or the evaluation.

### Team split for three people

| Role | Owns | Phases |
| --- | --- | --- |
| Data and evaluation lead | Generator, chaos types, answer keys, baselines, results table | 1, 3 (trap set), 5 |
| Core engine lead | Fact store, Tiers 1–3, verifier, property tests | 2, 3 |
| AI and product lead | Gap detective, LLM adapter, rule learner, dashboard, Q&A, video | 4, 6, 7 |

Everyone reads the whole verifier and the certificate format. In the interview, any one of us must be able to explain why a match was accepted.

### Working habits

- One pull request per feature, with tests, reviewed by someone else.
- The scoring script runs in CI on every push, so a change that adds a wrong match is caught at once.
- Keep a `DECISIONS.md` file: one line per design choice and why. It doubles as interview notes.

## Pitch video and submission checklist

The 5-minute video should show one messy case solved live, then the numbers. Lead with the problem, end with the honest list.

### Video script

| Time | On screen | What we say |
| --- | --- | --- |
| 0:00–0:30 | Bank shows ₹48,820; orders say ₹50,000 | "Every D2C finance team asks this every week: where did ₹1,180 go?" |
| 0:30–1:00 | The AccountingBench finding | "Give this to an LLM alone and it may invent transactions to balance the books. We built an agent that can't." |
| 1:00–2:00 | Architecture diagram | Walk through fact store, match engine, gap detective, verifier gate. One sentence each. |
| 2:00–3:15 | Live run on a 500-record hard batch | Run `make run`. Open the ₹1,180 case: certificate, reason, suggested action. |
| 3:15–4:15 | Five-system results table | Match rate, wrong matches (zero for us), trap score, throughput, AI cost per 1,000 records. |
| 4:15–4:45 | Honest unknowns list | "Here is what we could not solve, and why." |
| 4:45–5:00 | Repo link and `make eval` | "Every number here comes from one command. Try to break it." |

### Submission checklist

- [ ] Public GitHub repo with README: four commands and the latest results table at the top
- [ ] `docker compose up` works on a fresh machine
- [ ] `make eval` reproduces every number in the video
- [ ] Architecture diagram as an image in the repo
- [ ] Full exception list for the reported seeds committed to the repo
- [ ] `DECISIONS.md` with each design choice and why
- [ ] 5-minute video, under the time limit, captions on
- [ ] Application form filled in, with deadline and team size confirmed

## Risks, limits and interview prep

The biggest risk is data that is too easy, which would make our numbers look cherry-picked. Most other risks are handled by refusing to guess.

### Risks

| Risk | Why it matters | What we do |
| --- | --- | --- |
| Fake data too easy | Judges distrust perfect scores on easy data | Hard level, worst seed reported, generator published for others to attack |
| Subset-sum too slow at scale | Search grows fast with candidates | Date windows, 2-second limit per solve, timeouts reported as unknowns |
| LLM cost and delay | Calls on every record would be slow and costly | LLM only on leftovers, caching, small-model comparison |
| Wrong fee rules | A wrong rate card creates false "fee mismatch" alerts | Versioned `rate_card.yaml` with dates and a source link per rule |
| Rules not yet in force | Proposed rules can be mistaken for live ones | Only rules in force are modelled (see note below) |
| Over-claiming novelty | A panel will know the prior work | We say "new combination" and cite the research we build on |

**Note on UPI MDR.** An NPCI proposal would add 0.4% MDR on some UPI merchant payments above ₹2,000, capped at ₹300. Razorpay's [blog](https://razorpay.com/blog/?p=27936) says NPCI deferred it with no new date, so CloseProof does not treat it as live. If it starts, it becomes one new dated line in the rate card.

### Limits we state openly

- One loop only: orders → Razorpay settlements → bank. No marketplaces, cash on delivery or payouts.
- Rupees only. International payments and currency conversion are out of scope.
- Synthetic data only. Real bank file formats vary more than our generator does.
- Journal entries are drafts. CloseProof never posts to an accounting system.

### Likely interview questions

| Question | Short answer |
| --- | --- |
| Why not let the LLM do everything? | LLMs can invent numbers to balance books. Our LLM proposes; the verifier decides with integer maths. |
| How do you know a match is right? | Every match has a certificate; the verifier recomputes it from source rows, to 0 paise, with no row used twice. |
| What if two answers fit? | The uniqueness check finds it, and we mark the case ambiguous instead of guessing. |
| How does it scale? | Most records clear in Tier 1 by joins. Solvers only see small date windows with time limits. |
| Where exactly is the AI? | Reading messy text, suggesting links, ranking ambiguous options, writing explanations, drafting rules. Never computing amounts. |
| How would this run in production? | Daily job on the real recon API and bank feed, the same verifier, a human approving AI-proposed fixes. |
| What would you build next? | Marketplace and COD settlements, more gateways, and a cash forecaster built on certified data. |
| What can't it do? | Anything outside the leak library. Those cases stay `UNEXPLAINED`, by design. |

## Glossary

| Word | Simple meaning |
| --- | --- |
| Reconciliation | Checking that two or more records of the same money agree, and explaining where they don't |
| Settlement | One payout from Razorpay to the shop's bank, covering many payments at once |
| UTR | The bank's reference number for a transfer, used to find it on the statement |
| MDR | Merchant discount rate: the fee a merchant pays on a card or other payment |
| Platform fee | The gateway's own fee for its service, separate from MDR |
| GST on fee | 18% tax charged on the gateway fee, which the merchant can usually claim back as input tax credit |
| Input tax credit (ITC) | GST a business paid on purchases that it can subtract from the GST it owes |
| Chargeback / dispute | A customer asks their bank to reverse a payment; if the merchant loses, the money is taken back |
| T+2 | Money arrives two working days after the payment day |
| Orphan payment | A payment that has no matching order in the shop's system |
| Paise | One hundredth of a rupee; all money in CloseProof is stored as whole paise |
| Certificate | A small equation that proves a match, where every number points to a source row |
| Verifier | The separate checker that redoes the maths before anything is accepted |
| Leak library | The list of known reasons money goes missing, each with a reason code |
| Subset-sum | Finding which items in a list add up exactly to a target total |
| CP-SAT | Google's solver that finds exact answers to puzzles like subset-sum |
| Backtest | Replaying a rule on past data with known answers to see if it is always right |
| Shadow mode | Running a new rule silently beside the old path to compare, without using its answers |
| Maker-checker | One person proposes a change and a different person approves it |
| Hash chain | Each log entry stores a fingerprint of the one before, so edits to history are detectable |

## Sources

- [Razorpay AI Buildathon](https://razorpay.com/buildathon): track brief, bar and program details
- [Razorpay settlement reconciliation docs](https://razorpay.com/docs/payments/settlements/reconciliation.md): settlement formula, recon fields, tracing steps
- [Razorpay disputes docs](https://razorpay.com/docs/payments/disputes): dispute states and lost-dispute deductions
- [Razorpay blog on refunds and MDR](https://razorpay.com/blog/refunds-and-mdr-in-payment-gateways/): fee not refunded, refund timing, cross-period mismatches
- [Razorpay blog on the UPI MDR proposal](https://razorpay.com/blog/?p=27936): proposed 0.4% MDR, deferred by NPCI
- [Zoho Books: recording Razorpay fees](https://www.zoho.com/in/books/kb/gst/record-razorpay-transactionfees.html): 18% GST on fees, card exemption up to ₹2,000, input tax credit
- [AccountingBench thread](https://threadreaderapp.com/scrolly/1946261211915468884): LLMs failing to close books and inventing transactions
- [VeriFin](https://huggingface.co/papers/2608.10213): solver-based verification of LLM financial claims
- [The Subset Sum Matching Problem](https://arxiv.org/abs/2508.19218v1): algorithms for many-to-one financial matching
- [Recko profile on FitGap](https://us.fitgap.com/products/056013/recko): rule-based reconciliation platform
- [Microsoft Financial Reconciliation agent](https://learn.microsoft.com/en-us/copilot/finance/reconcile/reconcile-overview): AI-suggested reconciliation rules in Excel
