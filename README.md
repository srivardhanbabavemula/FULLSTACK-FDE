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

Only `evaluation/evaluate.py` reads `answer_key/`. A test checks that the pipeline produces the same outputs without it. Metric definitions are in the docstring of that script.

Results on the 3 keyed RFQs (19 lines), threshold 0.80:

| Metric | Run 1 | Run 2 | Run 3 (current) |
|---|---|---|---|
| extraction_accuracy | 0.8947 | 0.9474 | 1.0000 |
| match_precision | 1.0000 | 1.0000 | 1.0000 |
| match_recall | 0.7647 | 0.8235 | 0.8235 |

- Run 2 fixed hyphenated plurals (`v-belts` was not singularized).
- Run 3 added unit checking against `products.csv`, kept the Excel notes and read every message in a forwarded chain. The unit rule was written **after** run 2 showed a `PAIL`/`EA` mismatch, so the 1.0 is not an independent result.

Conflict detection and the fuzzy step were added after run 3. The six outputs are unchanged, so the figures still apply, and the fuzzy step is exercised only by tests.

These figures come from a very small sample that was visible during development, so they overstate what to expect on new RFQs. `rfq_04` to `rfq_06` have no answer key and are not scored.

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
