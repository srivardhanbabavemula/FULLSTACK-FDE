"""Score outputs/ against answer_key/. This is the only code that reads the answer key.

Definitions (a line is paired with the key line that has the same line number):
  extraction_accuracy  pairs with equal quantity and unit / max(key lines, output lines), summed over RFQs
  match_precision      correct part number among auto-accepted lines (needs_review false) / auto-accepted lines
  match_recall         correct auto-accepted lines / key lines that have a part number
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quote_desk import THRESHOLD  # noqa: E402


def ratio(top, bottom):
    return round(top / bottom, 4) if bottom else 0.0


def score(pairs):
    """pairs: [(key document, output document)] -> metrics."""
    n = dict.fromkeys(("total", "extracted", "accepted", "correct", "matchable", "part", "customer", "flags"), 0)
    mismatches = []
    for key, out in pairs:
        n["customer"] += key["customer_id"] == out["customer_id"]
        got = {line["line"]: line for line in out["lines"]}
        n["total"] += max(len(key["lines"]), len(out["lines"]))
        for want in key["lines"]:
            have = got.get(want["line"])
            expected = want["expected_part_number"]
            n["matchable"] += expected is not None
            if have is None:
                mismatches.append(f"{key['rfq_id']} line {want['line']}: missing")
                continue
            same_unit = (want["unit"] or "").upper() == (have["unit"] or "").upper()
            extracted = want["quantity"] == have["quantity"] and same_unit
            right = have["ridgeline_part_number"] == expected
            n["extracted"] += extracted
            n["part"] += right
            n["flags"] += sorted(want["flags"]) == sorted(have["flags"])
            if not have["needs_review"]:
                n["accepted"] += 1
                n["correct"] += right and expected is not None
            if not (extracted and right):
                mismatches.append(
                    f"{key['rfq_id']} line {want['line']}: expected {expected} x{want['quantity']} {want['unit']}, "
                    f"got {have['ridgeline_part_number']} x{have['quantity']} {have['unit']}")
    return {
        "threshold": THRESHOLD,
        "extraction_accuracy": ratio(n["extracted"], n["total"]),
        "match_precision": ratio(n["correct"], n["accepted"]),
        "match_recall": ratio(n["correct"], n["matchable"]),
        "additional_metrics": {
            "part_number_accuracy_all_lines": ratio(n["part"], n["total"]),
            "customer_accuracy": ratio(n["customer"], len(pairs)),
            "flag_exact_match_rate": ratio(n["flags"], n["total"]),
            "auto_accepted_lines": n["accepted"],
            "scored_lines": n["total"],
            "scored_rfqs": len(pairs),
            "mismatches": mismatches,
        },
    }


def main():
    def load(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    pairs = [(load(k), load(ROOT / "outputs" / k.name)) for k in sorted((ROOT / "answer_key").glob("*.json"))]
    results = score(pairs)
    (ROOT / "evaluation" / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
