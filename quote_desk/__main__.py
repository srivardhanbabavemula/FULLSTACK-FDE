"""python -m quote_desk [--repo PATH]"""
import argparse
from pathlib import Path

from .pipeline import run

parser = argparse.ArgumentParser(prog="quote_desk", description=__doc__)
parser.add_argument("--repo", default=Path(__file__).resolve().parents[1])
for name, result in run(parser.parse_args().repo).items():
    review = sum(line["needs_review"] for line in result["lines"])
    print(f"{name}: customer={result['customer_id']} lines={len(result['lines'])} needs_review={review}")
