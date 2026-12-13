# Every exception, medium difficulty

Seeds 100-104, 500 records each: the complete queue from the same runs that produced the published numbers, not a summary of it.

200 exceptions in all, of which 6 are honest unknowns - cases CloseProof would not guess at.

| Reason code | Cases |
| --- | --- |
| `ON_HOLD_DEFERRED` | 26 |
| `FEE_RATE_MISMATCH` | 20 |
| `DUPLICATE_ORDER` | 16 |
| `ROUNDING` | 16 |
| `DISPUTE_LOST_DEBIT` | 15 |
| `ADJUSTMENT` | 14 |
| `ORPHAN_PAYMENT` | 13 |
| `CAPTURE_DIFFERS_FROM_ORDER` | 11 |
| `FEE_ON_REFUND` | 11 |
| `HOLIDAY_DELAY` | 11 |
| `CROSS_PERIOD_REFUND` | 10 |
| `GST_ON_EXEMPT_CARD` | 10 |
| `PARTIAL_REFUND` | 8 |
| `NARRATION_GARBLED` | 7 |
| `OUTSIDE_RAZORPAY` | 6 |
| `UNMATCHED_BANK_CREDIT` | 6 |

## The honest unknowns, in full

| Seed | Exception | Amount (INR) | Rows | What CloseProof said | What the answer key says |
| --- | --- | --- | --- | --- | --- |
| 100 | EXC-0040 | 26,839.00 | bank:BNK-0021 | BNK-0021 credits 2683900 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |
| 100 | EXC-0041 | 30,541.00 | bank:BNK-0032 | BNK-0032 credits 3054100 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |
| 102 | EXC-0041 | 14,466.00 | bank:BNK-0010 | BNK-0010 credits 1446600 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |
| 102 | EXC-0042 | 36,514.00 | bank:BNK-0032 | BNK-0032 credits 3651400 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |
| 103 | EXC-0041 | 12,427.00 | bank:BNK-0051 | BNK-0051 credits 1242700 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |
| 104 | EXC-0037 | 22,175.00 | bank:BNK-0058 | BNK-0058 credits 2217500 paise and no settlement explains it | correct: this credit is not a Razorpay settlement |

The whole queue, one row per exception, is in [exceptions_medium_500.csv](exceptions_medium_500.csv).
