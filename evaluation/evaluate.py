"""Score the saved outputs/ against answer_key/. The only code that reads the answer key.

    python -m quote_desk            # generate predictions
    python evaluation/evaluate.py   # score them, write evaluation/results.json

Lines are paired one-to-one and in order by the wording in as_written only, never by
part number, quantity or unit, because those are what is being scored.
"auto-accepted" means needs_review is false.

  extraction_accuracy  pairs with equal quantity and unit / (pairs + missing + extra lines)
  match_precision      auto-accepted lines with the key's part number / all auto-accepted lines
                       (an extra line, or a part where the key has none, is wrong)
  match_recall         auto-accepted correct lines / key lines that have a part number
  review_rate          lines needing review / predicted lines
"""
import json
import sys
from pathlib import Path

from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quote_desk import THRESHOLD, needs_review  # noqa: E402

SAME_LINE = 60  # minimum wording similarity (0-100) for two lines to be the same request
THRESHOLDS = (0.6, 0.7, THRESHOLD, 0.9, 1.0)
COUNTS = ("missing_lines", "extra_lines", "wrong_part", "wrong_quantity", "wrong_unit",
          "reviewed_but_correct", "auto_accepted_but_wrong")


def align(key_lines, out_lines):
    """Order-preserving pairs (key index, output index) with the highest total similarity."""
    rows, cols = len(key_lines), len(out_lines)
    similarity = [[fuzz.token_set_ratio(k["as_written"].lower(), o["as_written"].lower())
                   for o in out_lines] for k in key_lines]
    best = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(cols - 1, -1, -1):
            paired = best[i + 1][j + 1] + similarity[i][j] if similarity[i][j] >= SAME_LINE else 0.0
            best[i][j] = max(paired, best[i + 1][j], best[i][j + 1])
    pairs, i, j = [], 0, 0
    while i < rows and j < cols:
        if similarity[i][j] >= SAME_LINE and best[i][j] == best[i + 1][j + 1] + similarity[i][j]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def ratio(top, bottom):
    return round(top / bottom, 4) if bottom else None


def sweep(judged, matchable):
    """Precision, recall and review rate at each threshold, with and without the flag rules."""
    rows = []
    for threshold in THRESHOLDS:
        row = {"threshold": threshold}
        for name, use_flags in (("confidence_and_flags", True), ("confidence_only", False)):
            accepted = [right for line, right in judged if not needs_review(
                line["ridgeline_part_number"], line["confidence"],
                line["flags"] if use_flags else [], threshold)]
            row[name] = {
                "auto_accepted": len(accepted),
                "precision": ratio(sum(accepted), len(accepted)),
                "recall": ratio(sum(accepted), matchable),
                "review_rate": ratio(len(judged) - len(accepted), len(judged)),
            }
        rows.append(row)
    return rows


def score(documents):
    """documents: [(key document, output document)] -> the contents of results.json."""
    n = dict.fromkeys(COUNTS, 0)
    pairs_total = extracted = correct = accepted = matchable = part_ok = customers = flags_ok = 0
    judged, errors = [], []  # judged: (output line, its part number is correct)

    for key, out in documents:
        rfq = key["rfq_id"]
        customers += key["customer_id"] == out["customer_id"]
        key_lines, out_lines = key["lines"], out["lines"]
        pairs = align(key_lines, out_lines)
        pairs_total += len(pairs)
        matchable += sum(line["expected_part_number"] is not None for line in key_lines)
        partner = {j: i for i, j in pairs}

        for i, line in enumerate(key_lines):
            if i not in partner.values():
                n["missing_lines"] += 1
                errors.append({"rfq_id": rfq, "key_line": line["line"], "output_line": None, "wrong": ["missing"]})

        for j, have in enumerate(out_lines):
            want = key_lines[partner[j]] if j in partner else None
            wrong = []
            if want is None:
                n["extra_lines"] += 1
                wrong.append("extra")
                right = False
            else:
                expected = want["expected_part_number"]
                if have["quantity"] != want["quantity"]:
                    wrong.append("quantity")
                if (have["unit"] or "").upper() != (want["unit"] or "").upper():
                    wrong.append("unit")
                extracted += not wrong
                n["wrong_quantity"] += "quantity" in wrong
                n["wrong_unit"] += "unit" in wrong
                same_part = have["ridgeline_part_number"] == expected
                part_ok += same_part
                if not same_part:
                    n["wrong_part"] += 1
                    wrong.append("part_number")
                right = same_part and expected is not None
                flags_ok += sorted(want["flags"]) == sorted(have["flags"])
            judged.append((have, right))
            if not have["needs_review"]:
                accepted += 1
                correct += right
                n["auto_accepted_but_wrong"] += not right
            else:
                n["reviewed_but_correct"] += right
            if wrong:  # line numbers and field names only: no label values leave this script
                errors.append({"rfq_id": rfq, "key_line": want["line"] if want else None,
                               "output_line": have["line"], "wrong": wrong})

    scored = pairs_total + n["missing_lines"] + n["extra_lines"]
    return {
        "threshold": THRESHOLD,
        "extraction_accuracy": ratio(extracted, scored) or 0.0,
        "match_precision": ratio(correct, accepted) or 0.0,
        "match_recall": ratio(correct, matchable) or 0.0,
        "additional_metrics": {
            "review_rate": ratio(sum(line["needs_review"] for line, _ in judged), len(judged)),
            "counts": {"scored_rfqs": len(documents), "scored_lines": scored, "paired_lines": pairs_total,
                       "auto_accepted": accepted, "auto_accepted_correct": correct,
                       "key_lines_with_part": matchable, **n},
            "part_number_accuracy_paired_lines": ratio(part_ok, pairs_total),
            "flag_exact_match_rate": ratio(flags_ok, pairs_total),
            "customer_accuracy": ratio(customers, len(documents)),
            "threshold_comparison": sweep(judged, matchable),
            "line_errors": errors,
        },
    }


def main():
    def load(path):
        if not path.is_file():
            sys.exit(f"missing {path.relative_to(ROOT)}: run `python -m quote_desk` first")
        return json.loads(path.read_text(encoding="utf-8-sig"))

    keys = sorted((ROOT / "answer_key").glob("*.json"))
    if not keys:
        sys.exit("no answer keys found in answer_key/")
    results = score([(load(k), load(ROOT / "outputs" / k.name)) for k in keys])

    every = [line for p in sorted((ROOT / "outputs").glob("*.json")) for line in load(p)["lines"]]
    results["additional_metrics"]["review_rate_all_rfqs_unscored"] = ratio(
        sum(line["needs_review"] for line in every), len(every))
    (ROOT / "evaluation" / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
