# Decisions

One line per design choice, and why. Also our interview notes.

## Phase 1: generator and answer key

- **Money is integer paise everywhere.** Floats cannot represent 0.01
  exactly, and a reconciliation tool that is out by a paisa has no
  argument left. `generator/money.py` raises on a float.
- **Percentages are decimal strings, handled with `Decimal`.** YAML would
  otherwise turn `1.90` into a binary float before we ever see it.
- **Rounding is half up, stated in the rate card.** Bankers' rounding is
  defensible too, but it has to be one or the other, written down.
- **The rate card is a dated config file, never constants in code.** Rates
  change; "what the fee should have been" only means something with a
  date attached. A rate change sits mid-window on purpose, so the
  date-aware check has real work to do.
- **An ambiguous rate card is an error, not a guess.** Two rules that both
  match raise on load. The same instinct as `require_unique_candidate`
  in the match engine.
- **One file per reason code.** 14 small files beat one large one: a code
  can be read, tested and argued about on its own, and the registry is
  the only place that knows the order.
- **Each planted problem records two numbers.** `delta_paise` is its
  effect on the bank credit, which is what the invariant checks.
  `paise` is the figure the detective must name. For `FEE_ON_REFUND`
  these differ: the refund moved the money, the kept fee is the leak.
- **The generator refuses to write data that does not add up.** The
  identity (ledger expected − expected fee and GST + planted deltas ==
  credit) is checked for every bank credit first. A wrong answer key
  would silently corrupt every accuracy number we report.
- **Traps carry no gap.** A decoy that also moved money could make a
  system that fell for it look right. Money-moving chaos and traps never
  share a row, and settlements with a planted one-paisa rounding are kept
  out of the net-equality traps.
- **Traps are solved exactly, not approximately.** To make one
  settlement's net equal another's, we binary-search the gross amount
  whose net is exactly the target, and change the order amount with it.
  No trap is created by faking a number that the fee rules contradict.
- **`ensure_all_codes` plants every code before filling the rest at
  random.** A batch that quietly lacked a code would turn a missing
  feature into a perfect score.
- **Byte-stable writing: fixed columns, fixed row order, LF endings, one
  seeded `Random`.** "Same seed, same files" is checked by the test suite
  and by CI, not asserted in a slide.
- **`manifest.json` records a SHA-256 per file.** Reproducibility someone
  else can verify.
- **Unrelated bank activity is included,** and listed in the answer key,
  because a real statement is not only Razorpay credits.
- **Bank line *N* in file order is `BNK-000N`.** The statement has no id
  column, as real ones do not; the position is the link.
- **Python 3.13 locally, 3.12 in CI.** The design document says 3.12; no
  3.13-only syntax is used.

## Phase 2: fact store, Tiers 1-2, verifier, scoring

- **SQLite by default, Postgres by URL.** The design names PostgreSQL 16,
  and `CLOSEPROOF_DB_URL` still points at it. The default is a SQLite
  file so a judge can clone the repo and reconcile a batch with no
  server, and so CI needs no service container. The SQL is portable:
  integers for money, JSON for what varies, SQLAlchemy 2 Core.
- **`common/` exists so the engine never imports the generator.** Money,
  the working-day calendar and the rate card are shared; the generator is
  test data and must not be a dependency of the thing being tested.
- **Fact ids are prefixed by source: `payment:pay_0101`,
  `recon:pay_0101`.** The design document writes them bare, but a recon
  row and a payment share an id in the real report, and the verifier
  needs one id to mean one row.
- **A settlement is not a fact.** It is the group of recon rows sharing a
  `settlement_id`, named `settlement:setl_0007`. The certificate for it
  targets the bank credit and uses the rows as terms, so nothing has to
  invent a row that no file contains.
- **Bank line *N* in file order is `BNK-000N`.** A real statement has no
  id column. The generator, the loader and the answer key all use the
  position, so the three agree without passing anything between them.
- **A tier proposes only what its own arithmetic already balances.** It
  would be sloppy to send the verifier an equation we know is false, and
  it keeps rejections meaningful: a rejection now means a bug or
  tampering, not an ordinary unmatched case. Unbalanced cases leave as
  leftovers with the gap in paise, which is what the gap detective will
  take.
- **`require_unique_candidate` is read both ways.** A rule fires only
  when the case has exactly one candidate *and* that candidate has
  exactly one case. Without the second half, two settlements of the same
  amount could take each other's credit depending on which was processed
  first.
- **Double use is checked per link.** A payment is proved once against
  its order and once against its settlement line: different claims about
  the same row, not a double spend. Within one certificate a settlement
  line appears three times on purpose (amount, fee, GST).
- **The verifier re-reads the CSVs itself.** Check 1 compares a fresh
  hash of each source row with the one stored at load time, so a row
  edited after loading cannot be used as proof. It also means the
  verifier shares no loading code with ingest.
- **The fee check prices a payment on its capture date, not its
  settlement date.** The first version used the settlement date and
  flagged 19 payments on seed 100 instead of 5: a rate change that took
  effect between capture and settlement was being applied backwards.
- **Check 6 reports, it does not reject.** A settlement whose arithmetic
  is exact did pay what it paid; a fee that disagrees with the rate card
  is a separate exception with its own paise, which is idea 3 in the
  design document. Rejecting the match would hide a proved transfer
  because of an unrelated finding.
- **An uncheckable reason is refused.** Check 5 looks the code up in a
  table of checks. A reason the verifier cannot re-derive is not accepted
  on trust, which is what keeps phase 4's LLM honest before it is even
  written.
- **The verifier's property tests assert the right thing.** "Every
  tampered certificate is rejected" is false: swapping `fee` for `tax` on
  a UPI payment changes nothing, because both are zero. The property is
  that a certificate is accepted if and only if its terms really add up
  to its target.
- **One broken case makes one exception.** A settlement that does not
  balance used to produce three rows: the imbalance, an unmatched
  settlement and an unmatched credit. The queue now names each case once.
- **The match rate is reported against the truth, not against what we
  tried.** A payment whose captured amount differs from its order still
  counts in the denominator, so the capture-difference cases cost us
  match rate and show up as exceptions. Flattering the metric by
  excluding them would make it useless.

## Phase 3: subset-sum and the trap set

- **A loose row is a data condition, not a planted leak.** Hiding the
  settlement grouping on some credits is what gives Tier 3 real work, and
  it is how a real payments-only export arrives. It is a generator flag
  (`--loose-rate`, on by default at hard difficulty), not a 15th reason
  code, because the 14 codes are a contract with the scorer.
- **Uniqueness is checked in both directions.** One group for this
  credit, and one credit for this group. The first half is the design's
  CP-SAT "forbid this set and solve again"; the second half is the same
  idea as Tier 2's two-way reading of `require_unique_candidate`.
- **Date windows escalate, narrowest first: 0, 2, then 7 days.** A wider
  window can add answers but never remove one, so a case that is
  ambiguous narrow is ambiguous wide, and widening is only worth doing
  when nothing fits at all. It also keeps most solves at a handful of
  candidates, which is what keeps them exact and fast.
- **Two solver backends, held to the same verdict by a property test.**
  CP-SAT is the design's choice; the exact depth-first search means the
  repo still reconciles if OR-Tools will not install, and disagreement
  between two independent solvers would be caught rather than trusted.
- **Amounts in the subset sum are signed.** A refund pays a negative
  amount, so a group can include it; the exact search bounds itself with
  the most and least the remaining rows could add up to.
- **A row worth zero paise is never a candidate.** It could be in or out
  of any group, which would make every answer ambiguous.
- **The solver's time limit is 0.5s, not the 2s the design suggests.**
  Measured: every group that is found is found in under a millisecond,
  and the slow solves are all cases with no exact answer - a credit one
  paisa off. Two seconds of proving that cost ten times the throughput
  and matched nothing extra. The candidate cap came down to 30 for the
  same reason.
- **The fee check moved out of the verifier into `checks/fees.py`.**
  Check 6 only sees rows inside an accepted certificate, so a fee
  overcharge on an unmatched settlement went unreported. The standalone
  check runs over every settled payment; the verifier keeps its own
  comparison, and the run asserts the two agree on the rows they share.
  Two implementations of one rule, holding each other honest.
- **The trap set states what must happen, including "match this".** Three
  of the seven decoys have a right answer. A trap set where refusing
  everything scores 100% would reward a system that does nothing.
- **The trap set found two of its own mistakes.** `DECOY_CREDIT_SAME_AMOUNT`
  was marked "must refuse", but one credit names Razorpay and the other
  does not, which is a real signal and a legitimate solve - so it became
  "match the right one", and a harder twin where both name Razorpay was
  added. `SUBSET_WITH_REFUND` failed because another decoy's rows sat
  inside its date window and made it genuinely ambiguous; each decoy now
  gets its own week.
- **The answer key carries a generator version.** The scorer regenerates
  a cached batch whose version has moved on. Without it, the first
  evaluation after adding loose rows quietly scored stale data and
  reported no Tier 3 work at all.
