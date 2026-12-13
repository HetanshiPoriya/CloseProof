"""CloseProof chaos data generator.

Produces the five input files a D2C shop would export, plus an answer key
that is never shown to CloseProof itself.

`GENERATOR_VERSION` is written into every answer key, and so is
`source_fingerprint()`: a hash of the generator's own code and of the
config files it reads. Anything that reads a batch from disk compares
both and regenerates when either differs.

The fingerprint is there because the version alone was not enough. A
cached batch for seed 100 was scored for a whole phase while the
generator had moved on underneath it, because the change that moved it
did not come with a version bump - the batch said 1.2, the generator
said 1.2, and the two were different data. A number nobody has to
remember to change is worth more than one they do.

  1.0  the 14 reason codes, traps, the checked answer key
  1.1  loose rows: credits whose lines carry no settlement_id (Tier 3)
  1.2  a garbled bank description whose reference column still carries
       the UTR is no longer counted as a planted problem: it links
       perfectly, so there is nothing anybody could honestly report
"""

GENERATOR_VERSION = "1.2"

# Files whose contents change what a batch looks like. The chaos modules
# and the writers are here; so are the rate card and the holiday list,
# because a batch's fees and dates come out of them. config/rules.yaml
# and the learned rules are not: they tell CloseProof how to match the
# data, and have no say in what the data is.
_FINGERPRINTED = (
    ("generator", "*.py"),
    ("generator/chaos", "*.py"),
    ("config", "rate_card.yaml"),
    ("config", "holidays.yaml"),
)


def source_fingerprint() -> str:
    """A hash of everything that decides what a generated batch holds.

    Twelve hex characters of SHA-256 over the generator's own source and
    the config it reads, by path, so the answer is the same on any
    machine and changes the moment any of it does.
    """
    import hashlib
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    digest = hashlib.sha256()
    for folder, pattern in _FINGERPRINTED:
        for path in sorted((root / folder).glob(pattern)):
            if path.name == "__init__.py" and folder == "generator":
                continue      # this file holds the fingerprint itself
            digest.update(path.relative_to(root).as_posix().encode("utf-8"))
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


__all__ = ["generate", "GENERATOR_VERSION", "source_fingerprint"]
