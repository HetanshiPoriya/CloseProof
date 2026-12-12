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
