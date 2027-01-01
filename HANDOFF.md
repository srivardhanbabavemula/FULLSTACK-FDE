# Handoff

## Run (PowerShell)
See "How to Run" in README.md.

## Inputs
| File | Shape |
|---|---|
| `products.csv` | 200 rows: part_number, description, category, unit, list_price, status, replaced_by, primary_warehouse |
| `cross_reference.csv` | 52 rows: competitor, competitor_part_number, ridgeline_part_number, notes, last_verified |
| `customers.csv` | 10 rows: customer_id, name, region, pricing_tier |
| `rfqs/` | 01 bulleted email, 02 PDF table, 03 Excel sheet, 04 handwritten PNG, 05 forwarded chain, 06 free-text email |

## Acceptance (from check_submission.py, which checks format only)
- Git repo with a clean tree; required files tracked.
- `README.md` (fixed headings, GitHub URL, mermaid block), `.env.example`, non-empty `.chat-history/`.
- `outputs/<rfq name>.json` for all 6 RFQs, and `evaluation/results.json`.
- No secrets in files or git history.

## Parsing risks
| Risk | Current handling |
|---|---|
| `NF-610338` maps to two parts | null, review |
| Part numbers disagree with each other or the description | null, `conflicting_evidence` |
| Cross-referenced part is discontinued | replacement, review |
| Same size, different series (A42/B42) | sizes match exactly; fuzzy step tolerates misspelled words only, always reviewed |
| Pieces requested, product sold by box | review with note |
| "the usual", "same as last order" | null, review (no order history) |
| Later messages change the list | two phrasings applied; others flagged |
| PDF or Excel layout changes | numbered PDF rows and Excel rows with a part, quantity or unit are kept and flagged; a renamed header loses lines |
| Request line with no bullet in a bulleted email | **silently skipped** |
| Photo | stub, no OCR |

## Architecture
| Module | Job |
|---|---|
| `quote_desk/extract.py` | text, PDF, Excel readers; quantity and unit normalisation |
| `quote_desk/match.py` | catalog loading, matching, review rules |
| `quote_desk/pipeline.py` | customer lookup, routing by file type, writing outputs |
| `quote_desk/models.py` | Pydantic schemas |
| `evaluation/evaluate.py` | only reader of the answer key |

## Verified on 2027-01-01
- PowerShell: `python -m quote_desk` wrote 6 outputs; `pytest` 62 passed.
- `evaluate.py`: extraction 1.0, precision 1.0, recall 0.8235 (3 RFQs, 19 lines), review rate 0.2632; definitions and limits in README.
- Commit state changes between sessions: check `git status`.
- `check_submission.py` on a committed scratch copy: 0 FAIL, 1 WARN (unpushed commit).

## Open
- README "Production" is a proposal; its volume and cost allowance are assumptions.
- New flag names (`conflicting_evidence`, `fuzzy_description_match`, `description_disagrees`) are assumptions.
- The challenge brief is not in this folder. Unconfirmed: flag names, metric definitions, unit codes, threshold 0.80, whether an LLM is required.
- 5 of 19 scored lines have flags that differ from the key.
- Rerun `check_submission.py` after that commit to rebuild `ridgeline-quote-desk.zip`.
