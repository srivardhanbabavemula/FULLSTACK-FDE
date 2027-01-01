# Ridgeline Quote Desk

Turns incoming requests for quote (email, PDF, Excel) into structured line items matched to Ridgeline part numbers. Anything uncertain goes to a person. All data is fictional.

## Repository

https://github.com/srivardhanbabavemula/FULLSTACK-FDE

## How to Run

Windows PowerShell, Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m quote_desk           # writes outputs\*.json
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluation\evaluate.py    # writes evaluation\results.json
.\.venv\Scripts\python.exe check_submission.py
```

No API key or network access is needed.

## Approach

Code is in `quote_desk/`: `extract.py` (one reader per format), `match.py`, `pipeline.py`, `models.py` (Pydantic schemas for extracted items and output files). `as_written` keeps the customer's wording and line order.

1. **Extract.** Text, PDF (PyMuPDF) and Excel (openpyxl) readers produce description, quantity and unit. In forwarded chains, corrections in newer replies are applied to the original list; a change that cannot be applied flags every line.
2. **Match**, in this order: cross-reference, Ridgeline part number (checked against `products.csv`), exact description, then fuzzy description (RapidFuzz). An exact description match needs every word, size and grade to appear on exactly one product. The fuzzy step only tolerates misspelled words: sizes and numbers must still match exactly, and the result always goes to review. If part numbers disagree with each other or with the description, no part is chosen.
3. **Units.** A stated unit that contradicts the catalog sends the line to review. A container named in the product description ("5 gallon pail") is converted to `EA` and noted.
4. **Review.** No price, stock or order history is invented. Unknown items get a null part number.

| Confidence | Meaning |
|---|---|
| 1.00 | Ridgeline part number given |
| 0.95 | Cross-reference |
| 0.85 | Unique description match |
| 0.70 | Cross-reference warning note, unit used as a tie-break, or a size the identified part does not state |
| 0.60 | Fuzzy description match |
| 0.00 | No match |

A line needs review when confidence is below 0.80, no part was found, or it carries a flag other than `derived_from_previous_line`. The confidence values are fixed rule ranks, not calibrated probabilities.

The photo (`rfq_04`) is a stub: there is no OCR step.

## Evaluation

Only `evaluation/evaluate.py` reads `answer_key/`. A test runs the pipeline with an audit hook that raises if it opens or lists that folder, and another checks that `quote_desk/` has no hard-coded part numbers or RFQ names. This isolates the code; it does not stop a person with the repository from reading the labels.

### Definitions

Lines are paired one-to-one and in order by `as_written` wording only, never by the fields being scored. Auto-accepted means `needs_review` is false.

| Metric | Definition |
|---|---|
| extraction_accuracy | pairs with the right quantity and unit / (pairs + missing + extra lines) |
| match_precision | correct auto-accepted / all auto-accepted; extra lines, or a part where the key has none, are wrong |
| match_recall | correct auto-accepted / key lines that have a part |
| review_rate | lines needing review / predicted lines |

### Results (3 keyed RFQs, 19 lines, threshold 0.80)

| extraction_accuracy | match_precision | match_recall | review_rate |
|---|---|---|---|
| 1.0000 (19/19) | 1.0000 (14/14) | 0.8235 (14/17) | 0.2632 (5/19) |

Missing, extra, wrong-part, wrong-quantity and wrong-unit lines: 0. Three lines with a correct part were still sent to review. Across all six RFQs the review rate is 0.4483 (13/29); `rfq_04` to `rfq_06` are not scored.

### Threshold comparison

| Threshold | Rule: auto-accepted / recall | Confidence only: auto-accepted / recall |
|---|---|---|
| 0.60 | 14 / 0.8235 | 17 / 1.0000 |
| 0.70 | 14 / 0.8235 | 17 / 1.0000 |
| 0.80 | 14 / 0.8235 | 16 / 0.9412 |
| 0.90 | 10 / 0.5882 | 11 / 0.6471 |
| 1.00 | 1 / 0.0588 | 1 / 0.0588 |

Precision is 1.0 in every row. The sample has no wrong match, so it cannot show the cost of a lower threshold, and it is no reason to move from 0.80. The flag rules, more than the threshold, decide what is reviewed.

### Limitations

- 19 lines is far too few to estimate real performance.
- Fixes were made after seeing earlier scores (hyphenated plurals, then unit handling), so these are not independent test results. Earlier recall was 0.7647, before the first fix.
- `flag_exact_match_rate` is 0.7368: 5 of 19 lines carry flags that differ from the key. Flag names are this project's own.
- Confidence values are fixed rule ranks, not probabilities.
- The metric definitions are ours; the challenge brief was not available to confirm them.

## Production

```mermaid
flowchart LR
    A[RFQ inbox] --> B[Extract lines]
    B --> C[Match: part no, cross-reference, description]
    C --> D{Needs review?}
    D -- no --> E[Draft quote]
    D -- yes --> F[Sales rep queue]
    F --> E
    F -. corrections .-> G[Cross-reference and synonym updates]
    G --> C
```

Not built: mail intake, review screen, pricing, order history, OCR.
