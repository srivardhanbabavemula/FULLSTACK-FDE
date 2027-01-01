# Ridgeline Quote Desk

Turns incoming requests for quote (email, PDF, Excel) into draft line items matched to Ridgeline part numbers. Anything uncertain goes to a person. It does not price, reserve stock or send quotes. All data is fictional.

## Repository

https://github.com/srivardhanbabavemula/FULLSTACK-FDE

| Path | Contents |
|---|---|
| `quote_desk/` | `extract.py`, `match.py`, `pipeline.py`, `models.py` |
| `evaluation/` | `evaluate.py` (only reader of `answer_key/`) and `results.json` |
| `outputs/` | One JSON draft per RFQ |
| `tests/` | Extraction, matching, evaluator and isolation tests |
| `requirements.txt` | Pinned dependencies |
| `HANDOFF.md` | Input shapes, parsing risks, open items |

## How to Run

Windows PowerShell with Python 3.12, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m quote_desk             # writes outputs\*.json
.\.venv\Scripts\python.exe -m pytest -q              # 62 tests
.\.venv\Scripts\python.exe evaluation\evaluate.py    # writes evaluation\results.json
.\.venv\Scripts\python.exe check_submission.py       # format checks and zip; commit first
```

Installing needs network access. Running needs no network, API key or environment variable.

Verified on 2027-01-01 (Windows 11, Python 3.12.10): a fresh virtual environment installed from `requirements.txt` passed all 62 tests.

## Approach

1. **Extract.** One reader each for text email, PDF (PyMuPDF) and Excel (openpyxl). `as_written` keeps the customer's wording and line order. In forwarded chains, later corrections are applied; a change that cannot be applied flags every line. A stated unit that contradicts the catalog goes to review; a container named in the product description ("5 gallon pail") becomes `EA` with a note.
2. **Match**, in this order: cross-reference, Ridgeline part number (checked against `products.csv`), exact description, fuzzy description (RapidFuzz). Exact description matching needs every word, size and grade on exactly one product. Fuzzy matching forgives spelling only, never sizes or numbers.
3. **Abstain.** Disagreeing or ambiguous evidence gives a null part number and a flag. Prices, stock and order history are never invented.
4. **Validate.** Pydantic schemas check every extracted item and output file.

| Confidence | Meaning |
|---|---|
| 1.00 | Ridgeline part number |
| 0.95 | Cross-reference |
| 0.85 | Unique exact description |
| 0.70 | Cross-reference warning note, unit tie-break, or a size the part does not state |
| 0.60 | Fuzzy description |
| 0.00 | No part chosen |

**Threshold 0.80.** A line needs review if confidence is below 0.80, no part was chosen, or it carries a flag other than `derived_from_previous_line`. The value was set before the first scoring run to sit between a unique exact match (0.85) and a doubtful one (0.70). Confidence values are rule ranks, not probabilities.

**Models.** The runtime uses no language model, embedding model or OCR service, so RFQ content stays on the machine that runs it. The handwritten photo (`rfq_04`) is therefore a review stub. The code was written with Claude Code (Anthropic, Claude Sonnet 5.6, plus a reviewer model whose name and provider were not shown). That assistant read the fictional data files during development; the region that processed them was not set or verified.

## Evaluation

`evaluation/evaluate.py` is the only code that reads `answer_key/`. A test runs the pipeline with an audit hook that raises if it opens or lists that folder. This isolates the code; anyone with the repository can still read the labels.

Lines are paired one-to-one and in order by `as_written` wording only. Auto-accepted means `needs_review` is false.

| Metric | Definition | Result |
|---|---|---|
| extraction_accuracy | right quantity and unit / (paired + missing + extra lines) | 1.0000 (19/19) |
| match_precision | correct auto-accepted / all auto-accepted | 1.0000 (14/14) |
| match_recall | correct auto-accepted / key lines that have a part | 0.8235 (14/17) |
| review_rate | lines needing review / predicted lines | 0.2632 (5/19) |

Scored on `rfq_01` to `rfq_03`. There were no missing, extra or wrong-part lines. Across all six RFQs the review rate is 0.4483 (13/29).

| Threshold | With flag rules: auto-accepted / recall | Confidence only: auto-accepted / recall |
|---|---|---|
| 0.60 and 0.70 | 14 / 0.8235 | 17 / 1.0000 |
| 0.80 | 14 / 0.8235 | 16 / 0.9412 |
| 0.90 | 10 / 0.5882 | 11 / 0.6471 |
| 1.00 | 1 / 0.0588 | 1 / 0.0588 |

Precision is 1.0 in every row. With no wrong match in the sample, the comparison cannot show what a lower threshold would cost, so it is no reason to change 0.80.

**Limitations**

- 19 lines cannot estimate real performance.
- Fixes were made after seeing scores (first run: extraction 0.8947, recall 0.7647), so these are not independent test results.
- The unit rule was written after scoring showed a unit mismatch; it moved extraction from 0.9474 to 1.0.
- During development the assistant loaded the key once for field names and types, and early evaluator output showed expected values for mismatched lines.
- 5 of 19 lines carry flags that differ from the key (`flag_exact_match_rate` 0.7368).
- `rfq_04` to `rfq_06` have no key.
- Metric definitions and flag names are this project's own.

## Production

This section is a proposal. **None of it is built.** Today's code is a local batch run that stops at the first file it cannot open.

```mermaid
flowchart TB
    C[Customer RFQ email or upload] --> IN
    subgraph US["AWS us-west-2 (Oregon), US data only"]
        IN[SES and S3 intake, encrypted] --> Q[SQS queue]
        Q --> P[Lambda: extract and match]
        P -. images and scans .-> O[Textract OCR]
        O -. text .-> P
        Q -- 3 failed attempts --> DLQ[Dead-letter queue]
        P --> DB[(RFQ, line and audit records)]
        DLQ --> F[(Failure record: file, stage, error, attempts)]
        F --> R
        DB --> R[Review screen, sign-in with MFA]
        R -- corrections --> DB
        R -- confirmed lines --> PR[Price and stock lookup]
        PR --> A{Authorised approver}
        A -- rejected --> R
        A -- approved --> QT[Send quote]
        QT -- customer accepts --> ST[Reserve or adjust stock, once]
        DB -. proposed cross-reference rows .-> CAT{Catalog owner approves}
        CAT -- tested release --> P
        M[CloudWatch metrics and alarms] -.- Q
        M -.- DLQ
        M -.- P
    end
    ERP[(ERP: prices and stock, US hosted)] --- PR
    ERP --- ST
    US -. encrypted backups .-> DR[us-east-2]
```

### US data residency
- Storage, processing and OCR in `us-west-2`; backups in `us-east-2`. Deny non-US regions with an organisation policy.
- Apply the [AWS AI services opt-out policy](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_ai-opt-out.html) before using Textract. Without it, AWS may keep content outside the region to improve its services.
- The customer's own mail provider, and the ERP's hosting, must be checked separately.

### Failures and monitoring
- Every received file gets a record with a status: received, drafted, in review, approved, sent or failed.
- Processing is idempotent on a file hash. After 3 attempts a file goes to the dead-letter queue and appears in the review screen. Nothing is dropped silently.
- Alarms: any dead-letter message, no draft 5 minutes after receipt, review queue older than 4 business hours, and a sharp change in review or no-match rate.
- Weekly: sample auto-accepted lines by hand, because a wrong match there raises no error.

### Review, authorisation, prices and stock
- A sales rep corrects part, quantity or unit. Every change records who, when, old value and new value.
- Prices come from the ERP by the customer's `pricing_tier`, only after parts are confirmed. The matcher never produces a price.
- A named approver releases each quote; discounts beyond the tier need a second approver.
- Stock is reserved only after approval and customer acceptance, with one idempotent transaction per quote line. Shortages and substitutes go back to review.
- Corrections are never learned automatically. A catalog owner approves new cross-reference rows and synonyms, and tests must pass before release.

### Estimated cost
Planning estimate. The volume is **assumed**: 2,000 RFQs a month, 10% needing one page of OCR.

| Item | Basis | Per month |
|---|---|---|
| OCR | 200 pages at [$1.50 per 1,000](https://aws.amazon.com/textract/pricing/) | $0.30 |
| Compute | 2,000 runs x 2 s x 1 GB at about $0.0000167 per GB-second (unverified rate) | under $0.10 |
| Storage, queue, database, sign-in, logs, email | unpriced allowance | $50 to $150 |
| Reviewer time | about 4,300 reviewed lines at an assumed 1 minute each | about 72 hours |

The reviewer figure uses the sample's 4.8 lines per RFQ and 45% review rate. It dominates the cost, so lowering the review rate safely matters more than compute. Build effort and ERP integration are not included.

### Latency
| Stage | Value |
|---|---|
| Local run of all six RFQs, with Python start-up | measured 0.8 to 1.0 s |
| Extract and match one file, in process | measured under 15 ms |
| Receipt to draft in production | target under 30 s, not measured |
| Receipt to approved quote | depends on reviewers; target same business day |

### Two-week priorities

| Working days | Work | Done when |
|---|---|---|
| 1 | Confirm units, flags, substitutes and approvers with sales; start collecting 50 labelled RFQs | Rules agreed, collection running |
| 2 | Per-file error handling and failure record | A corrupt file is recorded and the others still run |
| 3 to 4 | US intake, queue, storage, opt-out policy, alarms | A test email reaches a stored draft |
| 5 to 7 | Review screen with sign-in and audit trail | A rep can correct and approve a draft |
| 8 | Read-only ERP price and stock lookup | Approver sees both; nothing is written to the ERP |
| 9 to 10 | Score the 50 new RFQs, then pilot with one rep | Precision and review rate reported on unseen data |

OCR for handwriting, stock writes and automatic sending wait until the pilot shows the precision on unseen RFQs.
