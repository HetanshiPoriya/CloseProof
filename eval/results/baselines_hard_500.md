# Baselines: hard, 500 records, seeds [100, 101, 102, 103, 104]

| System | Match rate | Wrong matches | Reasons named | Wrongly named | Trap score | Unknowns | Refused by the gate | Records/s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rules_only` | 76.89% | **0** | 97 / 289 | 0 | 100% | 63 | 0 | 4820 |
| `no_detective` | 89.33% | **0** | 97 / 289 | 0 | 100% | 44 | 0 | 1304 |
| `no_verifier` | 96.45% | **0** | 275 / 289 | 0 | 100% | 28 | 0 | 1265 |
| `llm_only` | not run | - | - | - | - | - | - | - |
| `closeproof` | 96.45% | **0** | 275 / 289 | 0 | 100% | 28 | 0 | 1228 |
| `closeproof_llm_words` | 96.45% | **0** | 275 / 289 | 0 | 100% | 28 | 0 | 1170 |

## What each system is

- `rules_only`: keys and rules only: no subset-sum, no gap detective
- `no_detective`: the three tiers, with every gap left unexplained
- `no_verifier`: the same proposals, with nothing checking them
- `llm_only`: a model matches each credit; nothing verifies the answer - **not run**: no LLM provider configured: set CLOSEPROOF_LLM and ANTHROPIC_API_KEY to run this row
- `closeproof`: the whole system
- `closeproof_llm_words`: CloseProof, with a model writing the sentences
