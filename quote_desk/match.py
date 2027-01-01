"""Catalog loading and matching. Rules only: nothing here guesses."""
import csv
import re

THRESHOLD = 0.80  # below this a line goes to a person
CONFIDENCE = {"ridgeline_part_number": 1.0, "cross_reference": 0.95, "description": 0.85}
DOUBTFUL = 0.70  # cross-reference row with a warning note, or a unit used to break a tie

# ---------------------------------------------------------------- matching

SYNONYMS = [
    (r"(\d)\s*[\"”]", r"\1 "),                      # 2" -> 2
    (r"(\d+)#", r"\1 lb"),                          # 150# -> 150 lb
    (r"\b(\d+) (\d+/\d+)", r"\1-\2"),               # 1 1/2 -> 1-1/2
    (r"\b(\d+/\d+)-(\d+)\b", r"\1 \2"),             # thread 3/8-16
    (r"\b(\d{4})-(2rs|zz)\b", r"\1 \2"),
    (r"(?:rubber )?\bsealed\b", "2rs"),
    (r"(?:metal )?\bshielded\b", "zz"),
    (r"\bbrgs?\b", "bearing"),
    (r"\bgr(?:ade)?\s*(\d)\b", r"grade\1"),
    (r"\bhex cap screws?\b|\b(?:hex )?bolts?\b", "hexbolt"),
    (r"\bhyd\b\.?", "hydraulic"),
    (r"\baw\s*(\d+)", r"aw\1"),
    (r"\bfp\b", "full port"),
    (r"\bss\b|\bstainless(?: steel)?\b", "stainless"),
    (r"\bbuna(?:-n)?\b", "bunan"),
    (r"\bas568-", ""),
    (r"\bo-rings?\b", "oring"),
    (r"\blarge\b", "l"),
    (r"\bfood[ -]grade\b", "foodgrade"),
    (r"\bcut-resistant\b", "cut resistant"),
    (r"\bmerv\s*(\d+)", r"merv\1"),
    (r"\b3[ -]phase\b", "3phase"),
    # glue a number to its unit so "3 hp" can never match the 3 of "3-phase"
    (r"\b([\d./-]+)\s*(hp|micron|lb)\b", r"\1\2"),
    (r"\b(\d+)\s*gal(?:lon)?\b", r"\1gallon"),
]
FILLER = {"in", "x", "a", "of", "the", "with", "size", "deg"}


def attributes(text):
    """The set of words, sizes and grades that a description states."""
    text = text.lower()
    for pattern, replacement in SYNONYMS:
        text = re.sub(pattern, replacement, text)
    words = re.findall(r"[a-z0-9]+(?:[-./][a-z0-9]+)*", text)
    words = (w[:-1] if not re.search(r"\d", w) and len(w) > 3 and w.endswith("s") else w for w in words)
    return {w for w in words if w not in FILLER}


def load_reference(repo):
    def rows(name):
        with open(repo / name, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    products = {r["part_number"]: r for r in rows("products.csv")}
    for product in products.values():
        product["attributes"] = attributes(product["description"])
    cross = {}
    for row in rows("cross_reference.csv"):
        cross.setdefault(row["competitor_part_number"].upper(), []).append(row)
    return products, cross, rows("customers.csv")


def match(description, unit, products, cross):
    """Return (part number or None, method, confidence, flags)."""
    flags = []
    own = re.search(r"\bRL\d{6}\b", description, re.I)
    if own:
        part = own.group().upper()
        if part not in products:
            return None, None, 0.0, ["unknown_part_number"]
        return part, "ridgeline_part_number", CONFIDENCE["ridgeline_part_number"], flags

    theirs = re.search(r"\b(?:APX-[A-Z0-9-]+|NF-\d+|MRD\d+)\b", description, re.I)
    if theirs:
        rows = cross.get(theirs.group().upper(), [])
        targets = {r["ridgeline_part_number"] for r in rows}
        if len(targets) > 1:
            return None, None, 0.0, ["ambiguous_cross_reference"]
        if targets:
            notes = [r["notes"] for r in rows if r["notes"]]
            flags = [f"cross_reference_note: {n}" for n in notes]
            confidence = DOUBTFUL if notes else CONFIDENCE["cross_reference"]
            return targets.pop(), "cross_reference", confidence, flags
        flags = ["unknown_part_number"]
        description = description.replace(theirs.group(), " ")

    wanted = attributes(description)
    found = [p for p in products.values() if wanted and wanted <= p["attributes"]]
    confidence = CONFIDENCE["description"]
    if len(found) > 1 and unit:
        found = [p for p in found if p["unit"] == unit] or found
        confidence = DOUBTFUL
    if len(found) == 1:
        return found[0]["part_number"], "description", confidence, flags
    return None, None, 0.0, flags + ["ambiguous_description" if found else "no_match"]


def build_line(number, item, products, cross):
    unit, quantity = item["unit"], item["quantity"]
    flags, notes = list(item.get("flags", [])), list(item.get("notes", []))
    if re.search(r"\b(?:as last (?:order|time)|the usual)\b", item["description"], re.I):
        part, method, confidence = None, None, 0.0
        flags.append("needs_order_history")
    else:
        part, method, confidence, found_flags = match(item["description"], unit, products, cross)
        flags += found_flags

    if part and products[part]["status"] == "discontinued":
        replacement = products[part]["replaced_by"]
        notes.append(f"{part} is discontinued, replaced by {replacement or 'nothing'}")
        flags.append("discontinued_replaced")
        part = replacement or None

    if part:
        product = products[part]
        pack = re.search(r"(?:box|pack|case) of (\d+)", product["description"])
        if unit and unit != product["unit"]:
            if product["unit"] == "EA" and re.search(rf"\b{unit}\b", product["description"], re.I):
                notes.append(f"requested as {unit}; sold as EA")
                unit = "EA"
            else:
                flags.append("unit_mismatch")
                notes.append(f"requested unit {unit}, catalog unit {product['unit']}")
        if not unit and pack and quantity and quantity >= int(pack.group(1)):
            size = int(pack.group(1))
            unit = "EA"
            flags.append("possible_pack_conversion")
            notes.append(f"{quantity} pieces is {quantity / size:g} x {product['unit']} of {size}")
        unit = unit or product["unit"]
    if quantity is not None and quantity <= 0:
        notes.append(f"quantity {quantity} is not a positive number")
        flags.append("invalid_quantity")
        quantity = None
    if quantity is None:
        flags.append("quantity_missing")

    review_flags = [f for f in flags if f != "derived_from_previous_line"]
    return {
        "line": number,
        "as_written": item["as_written"],
        "quantity": quantity,
        "unit": unit,
        "ridgeline_part_number": part,
        "match_method": method if part else None,
        "confidence": confidence if part else 0.0,
        "needs_review": not part or confidence < THRESHOLD or bool(review_flags),
        "flags": flags,
        "note": "; ".join(notes) or None,
    }
