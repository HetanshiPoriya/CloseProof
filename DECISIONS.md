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

## Phase 4: the gap detective

- **Uniqueness beats minimality.** The design document asks for the
  smallest set of reasons that explains a gap. Built that way, the
  detective guesses: one full refund's kept fee can add up to exactly
  what an adjustment plus a partial refund add up to, and "fewest" would
  pick the shorter story with no evidence for it. The solver keeps the
  design's uniqueness check instead and reports every set that fits
  exactly, which is the same rule Tier 3 uses. Minimality is still what
  the search finds first, so a single reason that fits alone reads as
  simply as intended.
- **A reason code the verifier cannot check is refused**, so the gate
  grew a check per code - fourteen of them, each re-deriving the claim
  from the rows in integer paise, with its own calendar and rate card.
  `reasons.py` does not import the detective and shares no code with it.
  A test asserts that every code the detective can name has a check,
  which is how a new leak module cannot quietly ship unverifiable.
- **One paisa may be declared rather than proved.** A rounding difference
  has no row to point at. A tolerance would hide it, and refusing the
  match loses a credit that is provably right to within a paisa. So a
  certificate may carry a `residual_paise`: at most one paisa, only when
  `ROUNDING` is cited, and check 2 verifies the claim rather than taking
  it. It is the only inexactness anywhere in CloseProof, it is always
  reported as an exception, and the journal entry gets its own rounding
  line. This is what took medium difficulty from 92.89% to 100%.
- **Held money is not this batch's money.** A held payment leaves the
  batch short, and the design treats that as a gap to explain. Doing it
  that way makes two batches name the same order - the one that held it
  and the one that released it - which check 3 refuses, correctly. So the
  held payment's order is only named by the batch that actually pays it,
  and both sides of the hold are reported as findings instead: an
  explanation that moves no money, which goes through check 5 on its own
  without a sum.
- **An unmatched credit and an unmatched settlement a paisa apart are
  paired only if that pairing is unique in both directions.** Nothing in
  the files links them - the bank text lost the reference and the amount
  is not exact - so this is the one place a match is made on arithmetic
  alone. The two-way uniqueness test is what keeps it honest, and the
  trap set still scores 100%, including the decoy built from two credits
  one paisa apart.
- **The LLM writes sentences, never numbers.** It may only return
  templates with placeholders, and a template is rejected if it contains
  a single digit, uses an unknown placeholder, or drops the amount. The
  default provider is `none`: the hand-written templates are used and no
  call is made, so the pipeline has no dependency on a model being
  reachable, and the evaluation numbers above were produced with no model
  in the loop at all. When one is configured, temperature is zero,
  answers are cached on disk, and every call is audited with what was
  accepted and what was rejected and why.
- **The answer key stopped counting a problem nobody could see.** The
  generator garbles a bank description, but the reference column is a
  separate field and sometimes still holds the UTR in full - in which
  case the credit links perfectly and there is nothing to report. Those
  injections are no longer counted as planted (generator 1.2), because
  scoring them would reward inventing a problem. Batches asked to show
  every code keep the reference blank, so the code they exist to
  demonstrate is really there.
- **A refused explanation is an honest unknown, not a failed run.** The
  exit code and the `rejected` column count refused *matches* only. An
  explanation the verifier turns down leaves the gap unexplained, with
  the check that failed written into the exception - which is the whole
  point of putting the detective behind the same gate.

## Phase 5: baselines and the full evaluation

- **Every system is the same code with switches, not a rewrite.**
  `run.Setup` chooses which tiers run, whether the gap detective runs and
  whether the verifier runs at all. A baseline written separately would
  be a strawman: it would differ in a hundred small ways and the
  comparison would prove nothing.
- **The LLM-only row is empty on purpose.** There is no API key in this
  environment, so `eval/llm_only.py` exists, takes the same files and the
  same date windows at temperature zero, and the table prints "not run"
  with what to set to run it. Filling that row with a plausible number
  would be the one thing this project is arguing against.
- **The small-LLM row has to be identical, and a test says so.** A model
  only ever supplies wording, so `closeproof_llm_words` must produce the
  same match rate, the same paise and the same reason codes as
  `closeproof`. The row is in the table because *identical* is the
  result. If it ever differs, a model has reached the money.
- **Switching the verifier off changes no score on our data, and we
  report that.** The tiers do not propose wrong matches, so there is
  nothing for the gate to catch, and claiming otherwise would need data
  built to flatter it. What the gate is for is a different question - is
  this certificate *still* true? - so `eval/tamper.py` measures that
  instead: the files are edited after the facts are loaded, and the gate
  refuses 567 of 1,042 certificates it can no longer re-add. That is the
  honest demonstration, and it is in CI.
- **A baseline that matches less must not be shown as worse at
  everything.** Each row carries reasons named and wrongly named beside
  the match rate, because `rules_only` is not a bad system - it is a
  system that answers less often, and the table should show exactly that:
  76.89% against 96.45% on hard, with zero wrong matches in both.
- **The baselines runner fails the build on a wrong match by
  CloseProof**, not on a lower match rate. A rate can legitimately fall
  when the data gets harder. A wrong match cannot legitimately happen.

## Phase 6: the rule learner

- **The learner may not read the reporting seeds, and says so out loud.**
  `python -m learn` raises if any of 100-104 is passed to it. Every
  number CloseProof publishes is measured on those seeds; a rule learned
  from them would make all of them worthless. Learning happens on seeds
  1-5.
- **The answer key is never opened.** A candidate rule is judged by the
  verifier: every certificate it causes must be accepted, it must
  introduce no ambiguity, it must un-match nothing that was matched
  before, and it must close at least one case. That is a weaker test than
  scoring against the truth and it is the only one a real deployment has.
  A test greps the learner's source for `answer_key` and `Truth` to keep
  it that way.
- **Shadow mode is three clean backtests, and the ledger is in the
  repo.** `learn/ledger.json` records every candidate, its evidence,
  every backtest it has been through and why it was promoted, retired or
  left in shadow. A rule that fails once after promotion is retired
  immediately.
- **A rule that closes nothing is retired too.** It is not dangerous; it
  is clutter, and nobody reads a rule file full of rules that do nothing.
  On our data the UTR-prefix rule is exactly that: Tier 1 already reads a
  squashed UTR and Tier 2's hand-written rules already match on amount
  and date, so a prefix rule closed no case in three clean runs and the
  ledger retired it. That is a real result about the hand-written rules,
  and it is in the ledger for anyone to read.
- **What was learned is a label, not a match.** `OUTSIDE_RAZORPAY` says:
  no settlement in this batch can account for this credit, and money
  arriving with this description has never been a settlement in any batch
  we have seen. The second half is history, which the verifier cannot
  check - so it checks the half it can, from the facts: no settlement's
  UTR is readable on the line, and no settlement's own formula adds up to
  the amount. The history goes in the exception for a person to weigh.
  That took the reporting seeds from 12 honest unknowns to 6 on medium,
  with the scorer checking that not one labelled credit was really a
  settlement.
- **The design document's metric was "AI calls falling across five
  batches". We measure cases needing a person instead**, because
  CloseProof makes no AI calls in its matching at all and the wording
  calls are cached: an AI-call count would be a number about nothing. The
  honest version of the same claim is that what a person has to look at
  falls as the learner learns, and that is what `make learn` and the
  unknown counts show.
- **A wall clock was removed from the subset-sum search.** It belongs
  here because the learner is where it was noticed: the same hard batch
  scored 100% on an idle machine and 97.78% on a busy one, because a
  solve that ran out of seconds came back TIMEOUT rather than with its
  answer. The default backend is now the exact search, bounded by a node
  budget, which gives the same verdict on any machine. CP-SAT is still
  there behind `CLOSEPROOF_SOLVER=cpsat`, and the property test still
  holds the two to the same answers.
- **The gap solver still runs all three residuals, even though trying
  zero first and stopping would be faster.** The short-circuit was
  written and then thrown away. If one set of reasons adds to the gap
  exactly and a different set adds to it with a paisa of rounding, then
  two stories fit and only one of them is true. Stopping at the first
  would pick the exact one on no evidence beyond its being found first.
  Reporting both as AMBIGUOUS costs two extra solves per gap and keeps
  the promise that CloseProof does not guess, so the slower version is
  the one that shipped.

## Phase 7: dashboard, API, Q&A, and the submission

- **The Q&A does not let a model write the answer.** The design document
  asks for a chat box where the model may only answer from certificates
  through a `get_certificate` tool. We went further and took the pen off
  it: the answer is assembled from the certificate's own terms, with
  every amount read back from the facts, and a model may only reword
  what is already true. A tool that fetches certificates still leaves
  the model holding the sentence, and the sentence is where an invented
  number would go.
- **The rewrite passes a grounding gate.** Every amount in a reworded
  answer must be one the cited certificate can account for, and the
  certificate id must survive. Reading money out of English is
  deliberately generous: a gate that misses an amount lets an invention
  through, while a false alarm only costs us the model's wording. Dates,
  percentages, row ids and counts of rows are masked first, which is why
  `RCPT-2026-0015` is not read as 2,026 rupees.
- **An exception's own wording is grounded, and its suggested action
  too.** Those sentences were written by the verifier from the rate card
  and the rows, so quoting "55665 paise in fee" or "payments of INR
  2,000 or less" invents nothing. Scoping the gate this way was the
  difference between a gate that is honest and one that is theatre.
- **The dashboard reads the fact store, not the API.** The two run
  beside each other and a second hop would only add a way for them to
  disagree about what a run found.
- **The API is read-only, and a test holds it to that.** It walks
  `/openapi.json` and asserts the only non-GET route in the whole app is
  the Q&A, which writes nothing either. An API over a ledger should not
  be one careless commit away from an edit endpoint.
- **A certificate comes out of the API with the file, line number and row
  hash behind every term.** "Proves every match" has to mean a stranger
  can open the CSV and check the arithmetic by hand, otherwise it is
  just a word in a README.
- **The dashboard's formatting is a separate module with no Streamlit in
  it,** so the tables and the arithmetic are tested directly, and a test
  runs the app through Streamlit's own harness on all five screens.
- **`docker compose up` is checked by CI on a fresh machine,** because
  that is the claim being made. The Docker daemon was not running on the
  laptop this was built on, and a claim about a fresh machine is worth
  nothing if it was only ever tried on a warm one.
- **The record count went into the evaluation's output directory name.**
  A 5,000-record run had been quietly overwriting the 500-record run's
  outputs, and the first committed exception list was rebuilt from the
  wrong run: it showed 4 honest unknowns where the published table said
  6. The numbers were right and the list was wrong, which is the more
  dangerous way round, and it was caught only because the two were
  cross-checked.
- **Throughput is reported loosely and on purpose.** The same runs
  measured 506 to 714 records per second on a loaded machine and 3,300
  to 5,300 on an idle one. The other four columns do not move, because
  the solver is bounded by a node budget rather than a clock. We publish
  the figure and say which machine it came from rather than picking the
  flattering one.
- **The video is marked not done rather than described as done.**
  SUBMISSION.md ticks nothing on the strength of having been written:
  the script and shot list are in VIDEO.md, and recording needs a person
  at a screen.
- **A batch is stale unless the generator's own source hashes the same.**
  `_is_current` compared `GENERATOR_VERSION` and nothing else, so a
  cached batch for seed 100 was scored for a whole phase while the chaos
  modules had moved on underneath it without a version bump: the batch
  said 1.2, the generator said 1.2, and the two were different data. It
  was caught by reconciling a clean `git clone` and finding its bank
  statement differed from ours for the same seed. The answer key now
  carries `source_fingerprint()` - a hash of the generator's code and of
  the rate card and holiday list it reads - and either stamp differing
  regenerates the batch. `config/rules.yaml` and the learned rules are
  deliberately not in it: they say how CloseProof matches the data, not
  what the data is. A check nobody has to remember to update is worth
  more than one they do.
  The headline numbers survived it - 100.00% on medium, 96.45% on hard,
  zero wrong matches, the same 6 and 28 unknowns - but the per-seed split
  moved and the per-reason-code table was out of date, which is the kind
  of error that gets found by someone else if it is not found here.
- **Every scored batch gets its own SQLite file.** They shared the
  default store, so `make eval` in one window and `make test` in another
  collided on a certificate id, and a run that read a store another
  process was emptying failed with "the verifier and the fee check
  disagree" - an internal consistency assertion firing for an external
  reason. The assertion was right to fire; the two runs should never have
  been in the same file.
- **CI was red for three commits and nobody was watching it.** The run
  that added the Docker job also made CI install the web extra, which
  made the API and dashboard tests run there for the first time - and one
  of them failed on every push after that while passing locally. The
  cause: `AppTest.from_file("ui/app.py")` resolves a relative path
  against the calling file in some Streamlit versions and against the
  working directory in others, so the test looked for `tests/ui/app.py`.
  It is an absolute path now.
  Two habits came out of it. A clean virtual environment with exactly
  the extras CI installs catches this class of failure in a minute,
  without waiting for a push. And a green badge nobody looks at is worth
  nothing: the status is checked through GitHub's public API, which is
  also how the `docker compose up` claim was finally confirmed - that
  job passes, on a fresh machine, which is the only place it has ever
  been run.
- **The image installs from `pyproject.toml`, not from a hand-written
  list.** The dependencies were duplicated in the Dockerfile so that a
  code change would not reinstall them. That saved about a minute a build
  and left the image one forgotten edit away from disagreeing with the
  project about what it depends on - the same shape of bug as the stale
  batch, where two copies of a fact drifted apart. The slower layer is
  the honest one.
- **CI runs the evaluation and the test suite inside the image too.**
  `docker compose run --rm eval` was documented as the way to reproduce
  our numbers and had never been run. The claim a judge is handed is now
  the claim CI checks: the image builds, reconciles, serves both screens,
  scores a batch with zero wrong matches, and passes its own tests.
