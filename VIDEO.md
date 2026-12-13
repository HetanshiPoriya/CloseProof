# The five-minute video

The script, the shot list and the exact commands. Everything on screen
comes from this repository: no slide states a number that `make eval`
does not reproduce.

**Not recorded.** CloseProof is a personal project rather than an entry,
so there is no deadline on this and nothing depends on it. The script is
kept because it is a good walkthrough of the system: if you ever need to
show someone what CloseProof does in five minutes, start here.

## Before recording

```bash
git clean -xdf out eval/results/*.tmp      # start from nothing cached
make install
make data SEED=103 N=500 DIFFICULTY=hard   # the batch the demo uses
make run BATCH=data/seed_103               # so the dashboard has a run in it
make ui                                    # leave this running on :8501
```

Have two windows ready: a terminal with a large font, and the dashboard.
Nothing else. The run report, the exception queue and the certificate
screen are the only visuals apart from the diagram.

## Script

| Time | On screen | What we say |
| --- | --- | --- |
| 0:00-0:30 | The dashboard overview: bank credited against certified | "Every D2C finance team asks this every week. The bank paid less than the orders say. Where did the difference go, and which of these numbers can you sign your name to?" |
| 0:30-1:00 | `eval/results/baselines_hard_500.md`, the `llm_only` row | "Hand a ledger to a model on its own and it will balance the books by inventing a transaction. That is a measured finding, not a worry. So we built an agent that cannot: our `llm_only` row is not a number, it is the runner, unrun, because we have no key - and nothing in CloseProof's matching asks a model anything." |
| 1:00-2:00 | `docs/architecture.svg` | "Four files become facts, one row at a time, in integer paise with a hash each. Three match tiers *propose*: exact keys, rules in YAML, then subset-sum when the grouping is hidden. The gap detective explains a difference with one candidate generator per reason code. And then the part that matters: a separate verifier, with no AI in it, re-checks every claim from the rows. A certificate carries no amounts - only which fact, which field, which sign - so the verifier looks up every number itself. One check fails, the match is refused." |
| 2:00-3:15 | `make run BATCH=data/seed_103`, then the Certificate screen | "Five hundred records, hard difficulty, where fifteen per cent of credits have their grouping hidden. There is the run: certified matches, refused, and the honest unknowns. Open this settlement. Here is the equation, one term per row, each with the file and line it came from, and the fee and GST taken off each payment. It adds to the paisa. And this one, which did not: the gap is a refund that Razorpay charged a fee on, in a later period - named, with the rows, and with what to do about it." |
| 3:15-4:15 | `make baselines DIFFICULTY=hard` output | "Five systems, the same planted data, the same scorer. Rules alone: 76.89%. Add the tiers: 89.33%. Add the detective: 96.45%. Every row, wrong matches: zero. That column is the headline, and it is the one we would be fired for getting wrong." |
| 4:15-4:45 | `eval/results/exceptions_hard_500.md`, the unknown list | "And here is what we could not solve. Twenty-eight credits across five seeds, every one of them listed, with the check that failed. Four are the shop's other income, which has no right answer. We would rather hand a finance team twenty-eight questions than one invented answer." |
| 4:45-5:00 | `make eval` and the repository URL | "Every number you have seen comes from one command, on data our own generator plants and publishes. Clone it and try to break it." |

## The one case to show, in detail

Pick a `FEE_ON_REFUND` or `CROSS_PERIOD_REFUND` case from
`eval/results/exceptions_hard_500.csv` on seed 103: both have a gap a
viewer can follow in their head, and both name the rows. Open it on the
Certificate screen so the equation and the reason are in one shot.

Say the three sentences that make the point:

1. "The books expected this much; the bank paid that much."
2. "The difference is this refund and the fee charged on it - here are the rows."
3. "Nothing here is a model's opinion. The verifier re-derived it from the files."

## What not to do

- Do not read the architecture diagram aloud box by box. One sentence each.
- Do not claim the system is "AI-powered reconciliation". It is the
  opposite: the AI writes sentences and proposes rules, and neither can
  reach a number without passing the verifier.
- Do not show a number that is not in `eval/results/`. If a figure is not
  committed, it does not go in the video.
- Do not skip the unknown list to save time. It is the most persuasive
  thirty seconds in the whole video.

## Captions

Burn in captions (the checklist asks for them). The script above is
already close to a caption file: keep sentences short and avoid reading
long numbers aloud - put those on screen instead.
