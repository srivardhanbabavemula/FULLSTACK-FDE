"""Evaluator tests on made-up keys, plus proof that the runtime never touches the real ones."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.evaluate import score  # noqa: E402

WORDS = ["red widget", "blue sprocket", "green flange"]


def documents(changes=(), drop=(), extra=False):
    key = {"rfq_id": "r", "customer_id": "C", "lines": [
        {"line": i, "as_written": w, "quantity": i, "unit": "EA", "expected_part_number": f"P{i}", "flags": []}
        for i, w in enumerate(WORDS, 1)]}
    lines = [{"line": i, "as_written": w, "quantity": i, "unit": "EA", "ridgeline_part_number": f"P{i}",
              "confidence": 0.95, "needs_review": False, "flags": []} for i, w in enumerate(WORDS, 1)]
    for index, field, value in changes:
        lines[index][field] = value
    lines = [x for i, x in enumerate(lines) if i not in drop]
    if extra:
        lines.append(dict(lines[0], line=9, as_written="unrelated yellow gasket"))
    return [(key, {"customer_id": "C", "lines": lines})]


def metrics(**kwargs):
    result = score(documents(**kwargs))
    return (result["extraction_accuracy"], result["match_precision"], result["match_recall"],
            result["additional_metrics"]["counts"])


def test_perfect():
    assert metrics()[:3] == (1.0, 1.0, 1.0)


def test_dropped_middle_line_does_not_shift_the_others():
    extraction, precision, recall, counts = metrics(drop=(1,))
    assert (extraction, precision, recall) == (0.6667, 1.0, 0.6667)
    assert (counts["missing_lines"], counts["wrong_part"]) == (1, 0)


def test_extra_accepted_line_lowers_precision_and_extraction():
    extraction, precision, recall, counts = metrics(extra=True)
    assert (extraction, precision, recall, counts["extra_lines"]) == (0.75, 0.75, 1.0, 1)


def test_wrong_fields_are_counted():
    *_, counts = metrics(changes=[(0, "ridgeline_part_number", "P9"), (1, "quantity", 7), (2, "unit", "BX")])
    assert (counts["wrong_part"], counts["wrong_quantity"], counts["wrong_unit"]) == (1, 1, 1)
    assert counts["auto_accepted_but_wrong"] == 1


def test_accepting_a_part_where_the_key_has_none_is_wrong():
    docs = documents()
    docs[0][0]["lines"][0]["expected_part_number"] = None
    assert score(docs)["match_precision"] == 0.6667


def test_reviewed_correct_line_lowers_recall_only():
    extraction, precision, recall, _ = metrics(changes=[(0, "needs_review", True)])
    assert (extraction, precision, recall) == (1.0, 1.0, 0.6667)


def test_nothing_accepted():
    result = score(documents(changes=[(i, "needs_review", True) for i in range(3)]))
    assert result["match_precision"] == 0.0
    assert result["additional_metrics"]["threshold_comparison"][-1]["confidence_only"]["precision"] is None


def test_label_values_are_not_written_to_the_results():
    result = score(documents(changes=[(0, "ridgeline_part_number", "WRONG")]))
    assert "P1" not in str(result)


def test_runtime_cannot_touch_the_answer_key(tmp_path):
    shutil.copytree(ROOT / "rfqs", tmp_path / "rfqs")
    for name in ("products.csv", "cross_reference.csv", "customers.csv"):
        shutil.copy(ROOT / name, tmp_path)
    # any open or directory listing of answer_key/ raises, wherever the path points
    guard = """
import runpy, sys
def block(event, args):
    if event in ("open", "os.listdir", "os.scandir") and "answer_key" in str(args[:1]):
        raise RuntimeError("runtime touched the answer key")
sys.addaudithook(block)
sys.argv = ["quote_desk", "--repo", sys.argv[1]]
runpy.run_module("quote_desk", run_name="__main__")
"""
    subprocess.run([sys.executable, "-c", guard, str(tmp_path)], cwd=ROOT, check=True)


def test_runtime_source_has_no_hardcoded_parts_or_rfq_names():
    import re
    for path in (ROOT / "quote_desk").glob("*.py"):
        assert not re.search(r"RL\d{6}|rfq_0\d|answer_key", path.read_text(encoding="utf-8")), path.name
