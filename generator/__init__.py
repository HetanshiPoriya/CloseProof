"""CloseProof chaos data generator.

Produces the five input files a D2C shop would export, plus an answer key
that is never shown to CloseProof itself.

`GENERATOR_VERSION` is written into every answer key. Anything that reads
a batch from disk compares it and regenerates when it differs, so a
cached batch from an older generator can never be scored as if it were
current.

  1.0  the 14 reason codes, traps, the checked answer key
  1.1  loose rows: credits whose lines carry no settlement_id (Tier 3)
"""

GENERATOR_VERSION = "1.1"

__all__ = ["generate", "GENERATOR_VERSION"]
