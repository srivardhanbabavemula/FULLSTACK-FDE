import sys
from pathlib import Path

import openpyxl
import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quote_desk  # noqa: E402
from quote_desk.models import Line  # noqa: E402

REFERENCE = quote_desk.load_reference(ROOT)


def result(stem):
    path = next((ROOT / "rfqs").glob(f"{stem}*"))
    return quote_desk.process(path, *REFERENCE)


@pytest.mark.parametrize("stem, customer, count", [
    ("rfq_01", "C1003", 5), ("rfq_02", "C1007", 6), ("rfq_03", "C1010", 8),
    ("rfq_04", None, 1), ("rfq_05", "C1009", 3), ("rfq_06", "C1008", 6),
])
def test_customer_and_line_count(stem, customer, count):
    found = result(stem)
    assert (found["customer_id"], len(found["lines"])) == (customer, count)


@pytest.mark.parametrize("stem", ["rfq_01", "rfq_06"])
def test_email_wording_and_order_are_preserved(stem):
    source = next((ROOT / "rfqs").glob(f"{stem}*")).read_text(encoding="utf-8")
    positions = [source.index(line["as_written"]) for line in result(stem)["lines"]]  # verbatim
    assert positions == sorted(positions)


def test_pdf_keeps_the_whole_row():
    assert result("rfq_02")["lines"][0]["as_written"] == "1 APX-BB-6206ZZ Ball bearing 6206 ZZ shielded 12 EA"


def test_forwarded_chain_applies_changes_and_keeps_original_wording():
    motor, gasket, grease = result("rfq_05")["lines"]
    assert motor["as_written"] == "3 HP TEFC motor, 1800 rpm, 3 phase - qty 2"
    assert (motor["ridgeline_part_number"], motor["quantity"]) == ("RL110322", 2)  # 5 HP
    assert (gasket["quantity"], gasket["needs_review"]) == (40, True)
    assert (grease["quantity"], grease["unit"]) == (3, "CS")


def test_photo_is_a_stub():
    (line,) = result("rfq_04")["lines"]
    assert line["flags"] == ["stub"] and line["needs_review"] and line["note"]
    assert line["quantity"] is None and line["ridgeline_part_number"] is None


def test_pdf_row_that_cannot_be_split_is_kept():
    items = quote_desk.pdf_rows(["Line Part Description Qty UOM", "1 APX-VB-B55 V-belt B55 TBD"])
    assert items[0]["quantity"] is None and items[0]["flags"] == ["unreadable_row"]


def test_excel_row_without_quantity_is_a_line_not_a_footnote(tmp_path):
    book = openpyxl.Workbook()
    for row in (["Item #", "Desc.", "Qty", "UOM", "Notes"], ["NF-220418", "ball valve", None, "EA", None],
                [None, "Deliver to dock 2", None, None, None]):
        book.active.append(row)
    book.save(tmp_path / "q.xlsx")
    items, other, _ = quote_desk.xlsx_items(tmp_path / "q.xlsx")
    assert [i["quantity"] for i in items] == [None] and other == ["Deliver to dock 2"]


def test_zero_quantity_is_flagged():
    line = quote_desk.build_line(1, quote_desk.parse_item("A42 v-belt - qty 0"), *REFERENCE[:2])
    assert line["quantity"] is None and "invalid_quantity" in line["flags"] and line["needs_review"]


def test_schema_rejects_an_unreviewed_line_without_a_part():
    with pytest.raises(ValidationError):
        Line(line=1, as_written="x", quantity=1, unit="EA", ridgeline_part_number=None,
             match_method=None, confidence=0.0, needs_review=False, flags=[], note=None)
