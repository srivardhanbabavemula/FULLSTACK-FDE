"""Catalog loading and matching. Rules only: nothing here guesses."""
import csv
import re

from rapidfuzz import fuzz

THRESHOLD = 0.80  # below this a line goes to a person
CONFIDENCE = {"ridgeline_part_number": 1.0, "cross_reference": 0.95, "description": 0.85}
DOUBTFUL = 0.70  # warning note on the cross-reference, unit used as tie-break, or an unexplained size
FUZZY = 0.60  # a typo-tolerant match is a suggestion for a person, never an answer
WORD_SIMILARITY = 85  # each word of a fuzzy match must be this close (0-100) to a catalog word
SIZES = {"s", "m", "l", "xl", "zz"}  # like anything with a digit, these are never approximated
IDENTIFIER = re.compile(r"\b(?:(?P<own>RL\d{6})|APX-[A-Z0-9-]+|NF-\d+|MRD\d+)\b", re.I)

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


def abstain(flags, reason):
    return None, None, 0.0, flags + [reason]


def fuzzy_candidates(wanted, products):
    """Parts that state every size exactly and every other word approximately."""
    exact = {w for w in wanted if w in SIZES or re.search(r"\d", w)}
    words = wanted - exact
    if not words:
        return []
    return [p for p in products.values() if exact <= p["attributes"] and all(
        any(fuzz.ratio(word, other) >= WORD_SIMILARITY for other in p["attributes"]) for word in words)]


def match(description, unit, products, cross, notes=None):
    """Return (part number or None, method, confidence, flags). Reasons for abstaining go into notes.

    Order: cross-reference, Ridgeline part number, exact description, fuzzy description.
    """
    notes = [] if notes is None else notes
    flags, targets, warnings, via_cross = [], set(), [], False
    for hit in sorted(IDENTIFIER.finditer(description), key=lambda h: bool(h["own"])):
        code = hit.group().upper()
        rows = [] if hit["own"] else cross.get(code, [])
        parts = {code} if hit["own"] else {r["ridgeline_part_number"] for r in rows}
        if not parts:  # competitor number we do not know: the description may still identify it
            flags.append("unknown_part_number")
            continue
        if len(parts) > 1:
            notes.append(f"{code} maps to {', '.join(sorted(parts))}")
            return abstain(flags, "ambiguous_cross_reference")
        if not parts <= products.keys():
            notes.append(f"{parts.pop()} is not in the product catalog")
            return abstain(flags, "unknown_part_number")
        targets |= parts
        via_cross = via_cross or not hit["own"]
        warnings += [r["notes"] for r in rows if r["notes"]]

    wanted = attributes(IDENTIFIER.sub(" ", description))
    found = [p for p in products.values() if wanted and wanted <= p["attributes"]]

    if targets:
        described = sorted(p["part_number"] for p in found)
        if len(targets) > 1 or (described and not targets <= set(described)):
            notes.append(f"part numbers say {', '.join(sorted(targets))}; "
                         f"description says {', '.join(described[:5]) or 'nothing specific'}")
            return abstain(flags, "conflicting_evidence")
        part = targets.pop()
        method = "cross_reference" if via_cross else "ridgeline_part_number"
        flags += [f"cross_reference_note: {w}" for w in warnings]
        confidence = DOUBTFUL if warnings else CONFIDENCE[method]
        extra = sorted(w for w in wanted - products[part]["attributes"] if re.search(r"\d", w))
        if not found and extra:
            notes.append(f"{part} does not state: {', '.join(extra)}")
            flags.append("description_disagrees")
            confidence = DOUBTFUL
        return part, method, confidence, flags

    confidence = CONFIDENCE["description"]
    if len(found) > 1 and unit:
        found = [p for p in found if p["unit"] == unit] or found
        confidence = DOUBTFUL
    if len(found) == 1:
        return found[0]["part_number"], "description", confidence, flags

    reason = "ambiguous_description" if found else "no_match"
    if not found:
        found = fuzzy_candidates(wanted, products)
        if len(found) == 1:
            return found[0]["part_number"], "description", FUZZY, flags + ["fuzzy_description_match"]
        reason = "ambiguous_description" if found else "no_match"
    if found:
        notes.append(f"candidates: {', '.join(sorted(p['part_number'] for p in found)[:5])}")
    return abstain(flags, reason)


def needs_review(part, confidence, flags, threshold=THRESHOLD):
    """The one review rule, shared with the evaluator's threshold comparison."""
    return (not part or confidence < threshold
            or any(f != "derived_from_previous_line" for f in flags))


def build_line(number, item, products, cross):
    unit, quantity = item["unit"], item["quantity"]
    flags, notes = list(item.get("flags", [])), list(item.get("notes", []))
    if re.search(r"\b(?:as last (?:order|time)|the usual)\b", item["description"], re.I):
        part, method, confidence = None, None, 0.0
        flags.append("needs_order_history")
    else:
        part, method, confidence, found_flags = match(item["description"], unit, products, cross, notes)
        flags += found_flags

    if part and products[part]["status"] == "discontinued":
        replacement = products[part]["replaced_by"]
        notes.append(f"{part} is discontinued, replaced by {replacement or 'nothing'}")
        flags.append("discontinued_replaced")
        part = replacement if replacement in products else None
        if not part:
            flags.append("unknown_part_number")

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

    return {
        "line": number,
        "as_written": item["as_written"],
        "quantity": quantity,
        "unit": unit,
        "ridgeline_part_number": part,
        "match_method": method if part else None,
        "confidence": confidence if part else 0.0,
        "needs_review": needs_review(part, confidence, flags),
        "flags": flags,
        "note": "; ".join(notes) or None,
    }
