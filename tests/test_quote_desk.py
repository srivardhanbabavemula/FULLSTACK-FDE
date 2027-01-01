import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check_submission  # noqa: E402
import quote_desk  # noqa: E402

PRODUCTS, CROSS, CUSTOMERS = quote_desk.load_reference(ROOT)


def part(description, unit=None):
    return quote_desk.match(description, unit, PRODUCTS, CROSS)[0]


@pytest.mark.parametrize("description, expected", [
    ("A42 v-belts", "RL112676"),
    ("3 HP TEFC motor, 1800 rpm, 3 phase", "RL131571"),
    ("5 HP TEFC motor, 1800 rpm, 3 phase", "RL110322"),
    ('1" brass ball valve FP', "RL179507"),
    ("bolts 3/8 x 1 1/2 gr5", "RL142504"),
    ('2" flange gaskets 150#', "RL118373"),
    ("NF-610338", None),                # two cross-reference targets
    ("NF-778812", None),                # unknown competitor number
    ("forklift tires 18x7-8", None),
    ("brass ball valve", None),         # ambiguous: no size given
    ("RL999999", None),
])
def test_matching_never_guesses(description, expected):
    assert part(description) == expected


def test_unit_breaks_glove_tie():
    assert part("nitrile gloves L") is None
    assert part("nitrile gloves L", "BX") == "RL153354"


@pytest.mark.parametrize("text, quantity, unit", [
    ('1/2-13 x 2" grade 8 hex bolts, 2 boxes', 2, "BX"),
    ("forklift tires 18x7-8 x4", 4, None),
    ("o-rings 214 buna", None, None),
    ("nitrile gloves L - a few boxes", None, "BX"),
    ("20 ea 6204-2RS bearings", 20, "EA"),
])
def test_quantities(text, quantity, unit):
    item = quote_desk.parse_item(text)
    assert (item["quantity"], item["unit"]) == (quantity, unit)


def test_change_that_cannot_be_applied_is_flagged():
    text = "Subject: x\nalso add 4 belts.\n--- Original message ---\n- A42 v-belt - qty 2\n"
    assert "unapplied_change_in_thread" in quote_desk.forwarded_chain_items(text)[0]["flags"]


def test_outputs_are_valid_and_do_not_depend_on_the_answer_key(tmp_path):
    shutil.copytree(ROOT / "rfqs", tmp_path / "rfqs")
    for name in ("products.csv", "cross_reference.csv", "customers.csv"):
        shutil.copy(ROOT / name, tmp_path)
    results = quote_desk.run(tmp_path)  # no answer_key/ here
    assert len(results) == 6
    for stem, result in results.items():
        assert check_submission._validate_output(result, stem) == ([], [])
    assert results == quote_desk.run(ROOT)


def line_for(text):
    return quote_desk.build_line(1, quote_desk.parse_item(text), PRODUCTS, CROSS)


def test_stated_unit_that_contradicts_the_catalog_needs_review():
    line = line_for("bolts 3/8 x 1 1/2 gr5, 300 ea")
    assert line["needs_review"] and "unit_mismatch" in line["flags"]


def test_container_named_by_the_product_is_the_catalog_unit():
    line = line_for("AW46 hyd oil 5 gal, 6 pails")
    assert (line["quantity"], line["unit"]) == (6, "EA")
    assert "PAIL" in line["note"]


def test_change_in_the_newest_message_is_not_lost():
    text = ("Subject: a\nalso add 10 A42 belts.\n---------- Forwarded message ----------\n"
            "Subject: b\nthanks\n---------- Original message ----------\n- A42 v-belt - qty 2\n")
    assert "unapplied_change_in_thread" in quote_desk.forwarded_chain_items(text)[0]["flags"]


def test_excel_notes_reach_the_output():
    result = quote_desk.process(ROOT / "rfqs" / "rfq_03_tricounty.xlsx", PRODUCTS, CROSS, CUSTOMERS)
    assert "1/16 thk" in result["lines"][4]["note"]
