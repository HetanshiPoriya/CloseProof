# CloseProof. Phase 1 targets. Everything also runs as plain Python, so
# `make` is a convenience and never a requirement.

PY ?= python
SEED ?= 100
N ?= 500
DAYS ?= 45
DIFFICULTY ?= medium
OUT ?= data/seed_$(SEED)

.PHONY: help install data data-all test lint clean

help:
	@echo "make install                      install dependencies"
	@echo "make data SEED=100 N=500          make one planted batch"
	@echo "make data DIFFICULTY=hard         three overlapping problems per break"
	@echo "make data-all                     seeds 100-104, all difficulties"
	@echo "make test                         run the test suite"
	@echo "make clean                        remove generated data"

install:
	$(PY) -m pip install -e ".[dev]"

data:
	$(PY) -m generator.generate --seed $(SEED) --n $(N) --days $(DAYS) \
		--difficulty $(DIFFICULTY) --out $(OUT)

data-all:
	@for seed in 100 101 102 103 104; do \
		for diff in easy medium hard; do \
			$(PY) -m generator.generate --seed $$seed --n $(N) --days $(DAYS) \
				--difficulty $$diff --out data/seed_$$seed_$$diff --quiet || exit 1; \
			echo "seed $$seed $$diff ok"; \
		done; \
	done

test:
	$(PY) -m pytest

clean:
	rm -rf data/seed_* .pytest_cache
