"""One reader per RFQ format. as_written is the customer's wording, in the customer's order."""
import re

import openpyxl
import pymupdf

UNITS = {"ea": "EA", "each": "EA", "box": "BX", "boxes": "BX", "bx": "BX", "case": "CS",
         "cases": "CS", "cs": "CS", "pail": "PAIL", "pails": "PAIL", "pr": "PR", "pair": "PR",
         "pairs": "PR", "pk": "PK", "pack": "PK", "packs": "PK"}
UNIT_RE = "|".join(sorted(UNITS, key=len, reverse=True))



def number(text):
    """"12" -> 12, "2.5" -> 2.5, anything else -> None."""
    if not re.fullmatch(r"\d+(?:\.\d+)?", text or ""):
        return None
    value = float(text)
    return int(value) if value.is_integer() else value


def unit_code(text):
    """Catalog unit code; an unknown unit is kept so that it gets flagged, not dropped."""
    return UNITS.get(text.lower(), text.upper()) if text else None


# ---------------------------------------------------------------- extraction

def parse_item(text):
    """Split one free-text request line into description, quantity and unit."""
    body = re.sub(r"\([^)]*\)", " ", text).strip()
    patterns = (
        rf"[\s,–-]*\bqty\s*(?P<q>\d+)\s*(?P<u>{UNIT_RE})?$",
        rf"\s*\bx\s*(?P<q>\d+)\s*(?P<u>{UNIT_RE})?$",
        rf"(?:,|\s-)\s*(?P<q>\d+)\s*(?P<u>{UNIT_RE})?$",
        rf"(?:,|\s-)?\s*\ba few\s+(?P<u>{UNIT_RE})$",
        rf"^(?P<q>\d+)\s+(?:(?P<u>{UNIT_RE})\s+)?(?!hp\b|micron\b|in\b)(?=[A-Za-z0-9])",
    )
    for pattern in patterns:
        found = re.search(pattern, body, re.I)
        if found:
            groups = found.groupdict()
            quantity = number(groups.get("q"))
            unit = unit_code(groups.get("u"))
            description = (body[:found.start()] + " " + body[found.end():]).strip(" ,-")
            break
    else:
        quantity, unit, description = None, None, body
    return {"as_written": text, "description": description, "quantity": quantity, "unit": unit}


def email_items(text):
    bullets = re.findall(r"^\s*-\s+(.+?)\s*$", text, re.M)
    if not bullets:  # no bullets: the block under the first line that ends in ":"
        block = re.search(r":[ \t]*\n(.*?)(?:\n[ \t]*\n|\Z)", text, re.S)
        bullets = [ln.strip() for ln in block.group(1).splitlines() if ln.strip()] if block else []
    return [parse_item(b) for b in bullets]


def forwarded_chain_items(text):
    """Apply the corrections in the newer replies to the list in the original message."""
    newer, original = re.split(r"-+ Original message -+", text, maxsplit=1)
    # every message above the original, oldest first, so a later change wins
    messages = re.split(r"-+ Forwarded message -+", newer)[::-1]
    reply = "\n".join(re.split(r"^Subject:.*$", m, flags=re.M)[-1] for m in messages)
    items = email_items(original)

    def lines_about(noun):
        return [i for i in items if noun.rstrip("s").lower() in i["as_written"].lower()]

    def amend(item, sentence):
        item.setdefault("flags", []).append("amended_by_reply")
        item.setdefault("notes", []).append(f"changed by reply: {sentence}")

    unread = []
    for sentence in filter(None, (s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", reply))):
        understood = False
        swap = re.search(r"make the (\w+) (\d+(?:\.\d+)?)\s*([A-Za-z]+) not (\d+(?:\.\d+)?)", sentence, re.I)
        if swap:
            noun, new, measure, old = swap.groups()
            for item in lines_about(noun):
                item["description"], count = re.subn(
                    rf"\b{re.escape(old)}(\s*{measure}\b)", rf"{new}\1", item["description"], flags=re.I)
                if count:
                    amend(item, sentence)
                    understood = True
        bump = re.search(r"(?:bump|change|increase) the (\w+) to (\d+)", sentence, re.I)
        if bump:
            for item in lines_about(bump.group(1)):
                item["quantity"] = int(bump.group(2))
                amend(item, sentence)
                understood = True
        if not understood and re.search(r"\d|\b(?:add|drop|remove|cancel|instead|change|also|need|plus)\b", sentence, re.I):
            unread.append(sentence)
    if unread:  # never quote silently past a change we could not apply
        for item in items:
            item.setdefault("flags", []).append("unapplied_change_in_thread")
    return items


def pdf_items(path):
    rows = []
    with pymupdf.open(path) as document:
        for page in document:
            by_height = {}
            for x0, y0, _, _, word, *_ in page.get_text("words"):
                by_height.setdefault(round(y0 / 3), []).append((x0, word))
            rows += [" ".join(w for _, w in sorted(by_height[k])) for k in sorted(by_height)]
    return pdf_rows(rows), "\n".join(rows)


def pdf_rows(rows):
    """Table rows below the "Qty ... UOM" header: line, part number, description, quantity, unit."""
    items, in_table = [], False
    for row in rows:
        if re.search(r"\bQty\b.*\bUOM\b", row):
            in_table = True
            continue
        if not in_table or not re.match(r"\d{1,3}\s", row):
            continue
        found = re.match(r"\d{1,3}\s+(.+?)\s+(\d+(?:\.\d+)?)\s+([A-Za-z]+)$", row)
        if found:
            description, quantity, unit = found.groups()
            items.append({"as_written": row, "description": description, "quantity": number(quantity),
                          "unit": unit_code(unit)})
        else:  # a numbered row we cannot split is still a line: keep it for a person
            items.append({"as_written": row, "description": row.split(None, 1)[1], "quantity": None,
                          "unit": None, "flags": ["unreadable_row"]})
    return items


def xlsx_items(path):
    items, other, text, header, previous = [], [], [], None, ""
    for sheet in openpyxl.load_workbook(path, data_only=True):
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if c is None else str(c).strip() for c in row]
            if not any(cells):
                continue
            text.append(" ".join(cells))
            if header is None:
                if "Qty" in cells:
                    header = {name: i for i, name in enumerate(cells)}
                continue
            part, description, quantity, unit = (cells[header[k]] for k in ("Item #", "Desc.", "Qty", "UOM"))
            note = cells[header["Notes"]] if "Notes" in header else ""
            if not (part or quantity or unit):  # free text such as delivery instructions
                other.append(" ".join(c for c in cells if c))
                continue
            as_written = f"{part} {description}".strip()
            item = {"as_written": as_written, "description": as_written,
                    "quantity": number(quantity), "unit": unit_code(unit)}
            size = re.search(r"\bsame as above but (\d+(?:[-/]\d+)*)", description, re.I)
            if size:
                item["description"] = re.sub(r"^\d+(?:[-/]\d+)*", size.group(1), previous)
                item["flags"] = ["derived_from_previous_line"]
            else:
                previous = description
            if note:
                item["notes"] = [f"customer note: {note}"]
            items.append(item)
    return items, other, "\n".join(text)
