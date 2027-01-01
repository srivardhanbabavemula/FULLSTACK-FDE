"""rfqs/ -> validated outputs/*.json."""
import json
import re
from pathlib import Path

from .extract import email_items, forwarded_chain_items, pdf_items, xlsx_items
from .match import build_line, load_reference
from .models import Item, Result


def find_customer(text, customers):
    """Match on the company name, else on the sender's e-mail domain. Never guess."""
    compact = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    found = [c for c in customers if c["name"].lower().rstrip(".") in text.lower()]
    if not found:
        domains = {compact(d) for d in re.findall(r"@([a-z0-9-]+)\.", text, re.I)}
        found = [c for c in customers if any(compact(c["name"]).startswith(d) for d in domains)]
    return found[0] if len(found) == 1 else None


# ---------------------------------------------------------------- pipeline

def process(path, products, cross, customers):
    other, text = [], ""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        text = path.read_text(encoding="utf-8-sig")
        chain = re.search(r"-+ Original message -+", text)
        items = forwarded_chain_items(text) if chain else email_items(text)
    elif suffix == ".pdf":
        items, text = pdf_items(path)
    elif suffix == ".xlsx":
        items, other, text = xlsx_items(path)
    else:
        items = []

    lines = [build_line(n, Item.model_validate(item).model_dump(), products, cross)
             for n, item in enumerate(items, 1)]
    if not lines:  # images and anything unreadable: say so instead of inventing lines
        lines = [{
            "line": 1, "as_written": f"{path.name} (not transcribed)", "quantity": None, "unit": None,
            "ridgeline_part_number": None, "match_method": None, "confidence": 0.0, "needs_review": True,
            "flags": ["stub"], "note": "No line items could be read automatically (no OCR step); key in by hand.",
        }]
    customer = find_customer(text, customers)
    return Result.model_validate({
        "rfq_id": path.stem,
        "customer_id": customer["customer_id"] if customer else None,
        "customer_name": customer["name"] if customer else None,
        "lines": lines,
        "non_item_rows": other,
    }).model_dump()


def run(repo):
    repo = Path(repo)
    reference = load_reference(repo)
    (repo / "outputs").mkdir(exist_ok=True)
    results = {}
    for path in sorted((repo / "rfqs").iterdir()):
        result = process(path, *reference)
        (repo / "outputs" / f"{path.stem}.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        results[path.stem] = result
    return results
