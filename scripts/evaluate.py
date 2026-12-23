"""Compare extracted fields with the known answers in samples/expected.

Run: python scripts/evaluate.py [--engine auto|gemini|offline]
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402

from docextract.agent import run  # noqa: E402
from docextract.loader import load_file  # noqa: E402


def same(expected, actual):
    if isinstance(expected, str) and isinstance(actual, str):
        # OCR drops spaces, so compare letters and digits only.
        return re.sub(r"[\W_]", "", expected).lower() == re.sub(r"[\W_]", "", actual).lower()
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(expected - actual) < 0.005
    return expected == actual


def compare(expected, actual, prefix=""):
    """Yield (field, correct, expected, actual) for every expected value."""
    if isinstance(expected, dict):
        for key, value in expected.items():
            if value is not None:
                yield from compare(value, (actual or {}).get(key), f"{prefix}{key}.")
    elif isinstance(expected, list):
        for i, value in enumerate(expected):
            yield from compare(value, actual[i] if i < len(actual or []) else None, f"{prefix}{i}.")
        if len(actual or []) > len(expected):
            yield f"{prefix}extra_items", False, len(expected), len(actual)
    else:
        yield prefix.rstrip("."), same(expected, actual), expected, actual


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="auto", choices=["auto", "gemini", "offline"])
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    sys.stdout.reconfigure(encoding="utf-8")
    right = total = 0
    for answer in sorted((ROOT / "samples" / "expected").glob("*.json")):
        path = next(p for p in (ROOT / "samples").glob(answer.stem + ".*"))
        result = run(load_file(path), args.engine)
        rows = list(compare(json.loads(answer.read_text("utf-8")), result.data.model_dump()))
        good = sum(r[1] for r in rows)
        right, total = right + good, total + len(rows)
        print(f"{path.name:28} {good:3}/{len(rows):<3} fields  {result.validation.status:13} [{result.engine}]")
        for name, ok, want, got in rows:
            if not ok:
                print(f"    {name}: expected {want!r}, got {got!r}")
    print(f"\nOverall: {right}/{total} fields correct ({right / total:.1%})")


if __name__ == "__main__":
    main()
