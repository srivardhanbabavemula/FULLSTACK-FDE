import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check_submission  # noqa: E402
import quote_desk  # noqa: E402

PRODUCTS, CROSS, _ = quote_desk.load_reference(ROOT)


def line_for(text, products=PRODUCTS, cross=CROSS):
    return quote_desk.build_line(1, quote_desk.parse_item(text), products, cross)


def assert_abstains(line, flag):
    assert line["ridgeline_part_number"] is None and line["needs_review"]
    assert flag in line["flags"] and line["confidence"] == 0.0


@pytest.mark.parametrize("text", [
    "RL159429 #50 roller chain x 3",      # RL159429 is #40
    "RL159429 RL148520 roller chain x 1",  # two different part numbers
    "NF-220418 RL179507 ball valve x 1",   # cross-reference says 3/4, RL says 1
])
def test_conflicting_evidence_abstains(text):
    assert_abstains(line_for(text), "conflicting_evidence")


def test_agreeing_identifiers_report_the_cross_reference():
    line = line_for("NF-220418 RL134741 ball valve x 1")
    assert (line["ridgeline_part_number"], line["match_method"]) == ("RL134741", "cross_reference")


def test_identifier_with_a_size_the_part_does_not_have_needs_review():
    line = line_for("RL159429 99 ft roller chain x 1")
    assert line["ridgeline_part_number"] == "RL159429" and line["confidence"] == 0.7 and line["needs_review"]


def test_cross_reference_to_a_part_missing_from_the_catalog():
    cross = {"NF-1": [{"ridgeline_part_number": "RL000000", "notes": ""}]}
    assert_abstains(line_for("NF-1 x 2", cross=cross), "unknown_part_number")


def test_replacement_missing_from_the_catalog():
    products = {k: v for k, v in PRODUCTS.items() if k != "RL120374"}
    assert_abstains(line_for("RL150432 x 2", products=products), "unknown_part_number")


def test_typo_is_suggested_but_always_reviewed():
    line = line_for("6204-2RS bearng x 5")
    assert (line["ridgeline_part_number"], line["confidence"]) == ("RL171482", 0.6)
    assert line["needs_review"] and "fuzzy_description_match" in line["flags"]


@pytest.mark.parametrize("text", [
    "bearng x 5",                    # typo and no size
    "Chlorine residual test kit x 2",
    "forklift tires 18x7-8 x4",
    "B42 v-blet x 1",                # must not become A42
])
def test_uncertain_descriptions_abstain(text):
    line = line_for(text)
    assert line["ridgeline_part_number"] != "RL112676" and line["needs_review"]
    if not text.startswith("B42"):
        assert line["ridgeline_part_number"] is None


def test_one_letter_typos_never_produce_a_different_part():
    wrong = []
    for number, product in PRODUCTS.items():
        words = re.findall(r"\b[A-Za-z]{4,}\b", product["description"])
        for word in words:
            damaged = product["description"].replace(word, word[:2] + word[3:], 1)
            got = quote_desk.match(damaged, None, PRODUCTS, CROSS)[0]
            if got not in (None, number):
                wrong.append((damaged, number, got))
    assert wrong == []


def test_command_line_run_without_the_answer_key(tmp_path):
    shutil.copytree(ROOT / "rfqs", tmp_path / "rfqs")
    for name in ("products.csv", "cross_reference.csv", "customers.csv"):
        shutil.copy(ROOT / name, tmp_path)
    subprocess.run([sys.executable, "-m", "quote_desk", "--repo", str(tmp_path)], cwd=ROOT, check=True)
    written = sorted(p.name for p in (tmp_path / "outputs").iterdir())
    assert written == sorted(check_submission.OUTPUT_FILES)
    for name in written:
        text = (tmp_path / "outputs" / name).read_text(encoding="utf-8")
        assert "price" not in text
        assert json.loads(text) == json.loads((ROOT / "outputs" / name).read_text(encoding="utf-8")), f"{name} is stale"
    photo = json.loads((tmp_path / "outputs" / "rfq_04_handwritten.json").read_text(encoding="utf-8"))
    assert photo["lines"][0]["flags"] == ["stub"]
