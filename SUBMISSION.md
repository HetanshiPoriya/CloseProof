# Checklist

CloseProof is built to Track 04 of the Razorpay AI Buildathon, AI Finance
Controller, and is kept as a personal project rather than entered into
it. The checklist is still worth keeping: it is the list that made the
repository something a stranger can clone and reproduce. Every claim
below is either checked by CI or marked as not done - nothing is ticked
on the strength of having been written.

| Item | State | Where it is checked |
| --- | --- | --- |
| Public GitHub repo with a README: four commands and the results table at the top | done | [README.md](README.md) |
| `docker compose up` works on a fresh machine | **done, and observed passing** | the `docker` job in [ci.yml](.github/workflows/ci.yml) builds the image, reconciles a batch in it, and curls both the API and the dashboard. It has never run on the laptop this was built on - no Docker daemon there - so a fresh machine is the only kind it has run on, and its runs are green |
| `make eval` reproduces every number claimed anywhere in the repo | done | [eval/results/](eval/results/), rewritten by `make eval`; CI runs a smaller evaluation on every push and fails on a single wrong match |
| Architecture diagram as an image in the repo | done | [docs/architecture.svg](docs/architecture.svg) |
| Full exception list for the reported seeds committed | done | [eval/results/exceptions_medium_500.md](eval/results/exceptions_medium_500.md) and [exceptions_hard_500.md](eval/results/exceptions_hard_500.md), with every row in the matching `.csv` |
| `DECISIONS.md` with each design choice and why | done | [DECISIONS.md](DECISIONS.md) |
| 5-minute video, under the limit, captions on | **not done**, and optional now | [VIDEO.md](VIDEO.md) holds the script, the shot list and the commands. Recording needs a person at a screen; with no entry to make, it is worth doing only as a walkthrough |
| Application form filled in, with deadline and team size confirmed | not applicable | this is a personal project, not an entry |

## What anyone cloning this should run

```bash
docker compose up -d            # API on :8000 (docs at /docs), dashboard on :8501
make data SEED=100 N=500        # plant a batch
make run                        # reconcile it
make eval                       # score it on seeds 100-104 against the answer keys
make baselines                  # and every other system, on the same data
```

Then, to attack it:

```bash
make trapset     # the decoys: a match is only allowed when exactly one grouping fits
make tamper      # edit a file under a finished run; every affected match must be refused
make test        # the property tests, including the attacks on the verifier
```

## The two numbers to read first

- **Wrong matches: zero**, on both difficulties, on all five reporting
  seeds, and in every one of the five baseline systems. A wrong match is
  a certified match that disagrees with the answer key.
- **Honest unknowns: 6 on medium, 28 on hard**, listed in full with the
  check that failed. These are the cases CloseProof refused to guess at.

## Known limits, stated before anyone asks

- The data is planted by our own generator. That is why the generator is
  in the repository, the hard difficulty exists, and the worst seed is
  reported beside the average.
- `llm_only` is not a number. The runner is written and takes the same
  files; with no API key on the build machine, the row says "not run"
  rather than carrying a figure we did not measure.
- The throughput figures come from one laptop under load. They are in
  the results files rather than the pitch, because the wrong-match column
  is the claim and records per second is not.
