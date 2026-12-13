# Every exception, hard difficulty

Seeds 100-104, 500 records each: the complete queue from the same runs that produced the published numbers, not a summary of it.

303 exceptions in all, of which 28 are honest unknowns - cases CloseProof would not guess at.

| Reason code | Cases |
| --- | --- |
| `ON_HOLD_DEFERRED` | 43 |
| `CAPTURE_DIFFERS_FROM_ORDER` | 26 |
| `FEE_RATE_MISMATCH` | 22 |
| `DISPUTE_LOST_DEBIT` | 21 |
| `FEE_ON_REFUND` | 19 |
| `PARTIAL_REFUND` | 19 |
| `DUPLICATE_ORDER` | 17 |
| `HOLIDAY_DELAY` | 17 |
| `ORPHAN_PAYMENT` | 17 |
| `ADJUSTMENT` | 16 |
| `CROSS_PERIOD_REFUND` | 16 |
| `ROUNDING` | 16 |
| `GST_ON_EXEMPT_CARD` | 15 |
| `UNEXPLAINED` | 13 |
| `UNMATCHED_BANK_CREDIT` | 12 |
| `NARRATION_GARBLED` | 11 |
| `AMBIGUOUS` | 2 |
| `UNMATCHED_SETTLEMENT` | 1 |

## The honest unknowns, in full

| Seed | Exception | Amount (INR) | Rows | What CloseProof said | What the answer key says |
| --- | --- | --- | --- | --- | --- |
| 100 | EXC-0061 | 224,455.65 | bank:BNK-0013 recon:pay_0101 recon:pay_0102 recon:pay_0103 recon:pay_0104 recon:pay_0105 recon:pay_0106 recon:pay_0107 recon:pay_0108 recon:pay_0109 recon:pay_0110 recon:pay_0111 recon:pay_0112 recon:pay_0113 recon:pay_0114 recon:pay_0115 recon:pay_0118 recon:pay_0119 recon:pay_0121 recon:pay_0122 recon:pay_0123 recon:pay_0124 | 14 lines add up to BNK-0013, but so do 15 others; Tier 3 will not guess | no planted problem on these rows |
| 100 | EXC-0062 | 32,086.25 | bank:BNK-0014 recon:pay_0105 recon:pay_0106 recon:pay_0108 recon:pay_0109 recon:pay_0110 recon:pay_0112 recon:pay_0115 recon:pay_0116 recon:pay_0117 recon:pay_0118 recon:pay_0119 recon:pay_0120 recon:pay_0121 recon:pay_0122 recon:pay_0123 recon:pay_0124 | 9 lines add up to BNK-0014, but so do 10 others; Tier 3 will not guess | no planted problem on these rows |
| 100 | EXC-0063 | 34,405.00 | bank:BNK-0021 | the subset-sum solver returned TOO_MANY_CANDIDATES for BNK-0021 with 52 candidate lines | correct: this credit is not a Razorpay settlement |
| 101 | EXC-0051 | 321,313.74 | bank:BNK-0009 | no group of the 23 settlement lines near BNK-0009 adds up to it exactly | no planted problem on these rows |
| 101 | EXC-0052 | 204,367.25 | bank:BNK-0002 | the subset-sum solver returned TIMEOUT for BNK-0002 with 23 candidate lines | no planted problem on these rows |
| 101 | EXC-0053 | 120,778.41 | bank:BNK-0008 | the subset-sum solver returned TIMEOUT for BNK-0008 with 23 candidate lines | no planted problem on these rows |
| 101 | EXC-0054 | 3,362.00 | bank:BNK-0032 | the subset-sum solver returned TIMEOUT for BNK-0032 with 24 candidate lines | correct: this credit is not a Razorpay settlement |
| 101 | EXC-0055 | 75,665.15 | bank:BNK-0033 | the subset-sum solver returned TIMEOUT for BNK-0033 with 24 candidate lines | no planted problem on these rows |
| 101 | EXC-0056 | 59,879.00 | bank:BNK-0034 | the subset-sum solver returned TIMEOUT for BNK-0034 with 24 candidate lines | no planted problem on these rows |
| 101 | EXC-0057 | 29,082.00 | bank:BNK-0037 | the subset-sum solver returned TIMEOUT for BNK-0037 with 24 candidate lines | correct: this credit is not a Razorpay settlement |
| 102 | EXC-0055 | 64,356.11 | bank:BNK-0012 | no group of the 15 settlement lines near BNK-0012 adds up to it exactly | no planted problem on these rows |
| 102 | EXC-0056 | 64,787.01 | bank:BNK-0015 | no group of the 22 settlement lines near BNK-0015 adds up to it exactly | no planted problem on these rows |
| 102 | EXC-0057 | 140,870.44 | bank:BNK-0041 | no group of the 13 settlement lines near BNK-0041 adds up to it exactly | no planted problem on these rows |
| 102 | EXC-0058 | 28,577.00 | bank:BNK-0045 | the subset-sum solver returned TOO_MANY_CANDIDATES for BNK-0045 with 32 candidate lines | correct: this credit is not a Razorpay settlement |
| 102 | EXC-0059 | 34,040.00 | bank:BNK-0048 | the subset-sum solver returned TOO_MANY_CANDIDATES for BNK-0048 with 45 candidate lines | correct: this credit is not a Razorpay settlement |
| 103 | EXC-0057 | 359,030.42 | bank:BNK-0035 | no group of the 10 settlement lines near BNK-0035 adds up to it exactly | no planted problem on these rows |
| 103 | EXC-0058 | 79,479.97 | bank:BNK-0052 | no group of the 15 settlement lines near BNK-0052 adds up to it exactly | no planted problem on these rows |
| 103 | EXC-0059 | 23,869.00 | bank:BNK-0021 | the subset-sum solver returned TIMEOUT for BNK-0021 with 30 candidate lines | correct: this credit is not a Razorpay settlement |
| 103 | EXC-0060 | 24,709.00 | bank:BNK-0051 | the subset-sum solver returned TIMEOUT for BNK-0051 with 28 candidate lines | correct: this credit is not a Razorpay settlement |
| 104 | EXC-0056 | 1,429.00 | bank:BNK-0001 | no group of the 17 settlement lines near BNK-0001 adds up to it exactly | correct: this credit is not a Razorpay settlement |
| 104 | EXC-0057 | 88,984.80 | bank:BNK-0005 | no group of the 17 settlement lines near BNK-0005 adds up to it exactly | no planted problem on these rows |
| 104 | EXC-0058 | 87,005.42 | bank:BNK-0015 | no group of the 17 settlement lines near BNK-0015 adds up to it exactly | no planted problem on these rows |
| 104 | EXC-0059 | 30,643.41 | bank:BNK-0020 | no group of the 22 settlement lines near BNK-0020 adds up to it exactly | no planted problem on these rows |
| 104 | EXC-0060 | 84,784.41 | bank:BNK-0043 | no group of the 12 settlement lines near BNK-0043 adds up to it exactly | no planted problem on these rows |
| 104 | EXC-0061 | 22,175.00 | bank:BNK-0044 | no group of the 12 settlement lines near BNK-0044 adds up to it exactly | correct: this credit is not a Razorpay settlement |
| 104 | EXC-0062 | 84,784.42 | settlement:setl_0033 recon:pay_0359 recon:pay_0360 recon:pay_0362 recon:pay_0363 recon:pay_0364 recon:pay_0365 recon:pay_0366 recon:pay_0367 recon:pay_0368 | setl_0033 should have paid 8478442 paise and no bank credit matches it | planted on this settlement: NARRATION_GARBLED, ON_HOLD_DEFERRED, ROUNDING |
| 104 | EXC-0063 | 29,898.00 | bank:BNK-0023 | the subset-sum solver returned TOO_MANY_CANDIDATES for BNK-0023 with 34 candidate lines | correct: this credit is not a Razorpay settlement |
| 104 | EXC-0064 | 56,120.19 | bank:BNK-0055 | the subset-sum solver returned TOO_MANY_CANDIDATES for BNK-0055 with 31 candidate lines | no planted problem on these rows |

The whole queue, one row per exception, is in [exceptions_hard_500.csv](exceptions_hard_500.csv).
