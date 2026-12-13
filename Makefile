# CloseProof. Everything also runs as plain Python, so
# `make` is a convenience and never a requirement.

PY ?= python
SEED ?= 100
N ?= 500
DAYS ?= 45
DIFFICULTY ?= medium
OUT ?= data/seed_$(SEED)
BATCH ?= data/seed_$(SEED)

.PHONY: help install data data-all run eval eval-hard trapset baselines tamper learn api ui qa exceptions test clean

help:
	@echo "make install                      install dependencies"
	@echo "make data SEED=100 N=500          make one planted batch"
	@echo "make data DIFFICULTY=hard         three overlapping problems per break"
	@echo "make data-all                     seeds 100-104, all difficulties"
	@echo "make run BATCH=data/seed_100      reconcile one batch"
	@echo "make eval                         score seeds 100-104 against the answer keys"
	@echo "make trapset                      score the decoys on their own"
	@echo "make baselines                    the five-system table, same data"
	@echo "make tamper                       what the verifier catches when files change"
	@echo "make learn                        learn rules from the development seeds"
	@echo "make eval-hard                    the same, on hard difficulty"
	@echo "make exceptions                   write the full exception list"
	@echo "make api                          the read API on :8000, docs at /docs"
	@echo "make ui                           the dashboard on :8501"
	@echo "make qa Q=\"...\"                   ask the last run a question"
	@echo "make test                         run the test suite"
	@echo "make clean                        remove generated data and outputs"

install:
	$(PY) -m pip install -e ".[dev,web]"

data:
	$(PY) -m generator.generate --seed $(SEED) --n $(N) --days $(DAYS) \
		--difficulty $(DIFFICULTY) --out $(OUT)

data-all:
	@for seed in 100 101 102 103 104; do \
		for diff in easy medium hard; do \
			$(PY) -m generator.generate --seed $$seed --n $(N) --days $(DAYS) \
				--difficulty $$diff --out data/seed_$${seed}_$${diff} --quiet || exit 1; \
			echo "seed $$seed $$diff ok"; \
		done; \
	done

run:
	$(PY) -m run --batch $(BATCH)

eval:
	$(PY) -m eval.score --n $(N) --difficulty $(DIFFICULTY)

eval-hard:
	$(PY) -m eval.score --n $(N) --difficulty hard

trapset:
	$(PY) -m eval.trapset

baselines:
	$(PY) -m eval.baselines --n $(N) --difficulty $(DIFFICULTY)

tamper:
	$(PY) -m eval.tamper --n $(N)

learn:
	$(PY) -m learn --n 300 --difficulty hard

test:
	$(PY) -m pytest

clean:
	rm -rf data/seed_* out .pytest_cache closeproof.db

api:            ## run the read API on http://localhost:8000 (docs at /docs)
	$(PY) -m uvicorn api.app:app --host 0.0.0.0 --port 8000

qa:             ## ask the last run a question: make qa Q="why did I get 48,820?"
	$(PY) -m qa $(Q)

ui:             ## run the dashboard on http://localhost:8501
	$(PY) -m streamlit run ui/app.py

exceptions:     ## write the full exception list of the published runs
	$(PY) -m eval.exception_list --all
