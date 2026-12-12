# Baselines: medium, 500 records, seeds [100, 101, 102, 103, 104]

| System | Match rate | Wrong matches | Reasons named | Wrongly named | Trap score | Unknowns | Refused by the gate | Records/s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules_only` | 92.89% | **0** | 70 / 188 | 0 | 100% | 29 | 0 | 4294 |
| `no_detective` | 92.89% | **0** | 70 / 188 | 0 | 100% | 29 | 0 | 3406 |
| `no_verifier` | 100.00% | **0** | 188 / 188 | 0 | 100% | 12 | 0 | 3506 |
| `llm_only` | not run | - | - | - | - | - | - | - |
| `closeproof` | 100.00% | **0** | 188 / 188 | 0 | 100% | 12 | 0 | 3235 |
| `closeproof_llm_words` | 100.00% | **0** | 188 / 188 | 0 | 100% | 12 | 0 | 3422 |

## What each system is

- `rules_only`: keys and rules only: no subset-sum, no gap detective
- `no_detective`: the three tiers, with every gap left unexplained
- `no_verifier`: the same proposals, with nothing checking them
- `llm_only`: a model matches each credit; nothing verifies the answer - **not run**: no LLM provider configured: set CLOSEPROOF_LLM and ANTHROPIC_API_KEY to run this row
- `closeproof`: the whole system
- `closeproof_llm_words`: CloseProof, with a model writing the sentences
