"""Command line: python -m docextract samples -o outputs"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from .agent import run
from .gemini import EngineError
from .loader import LoadError, load_file

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt"}


def main() -> int:
    parser = argparse.ArgumentParser(prog="docextract", description="Extract validated JSON from documents.")
    parser.add_argument("paths", nargs="+", type=Path, help="files or folders")
    parser.add_argument("-o", "--output", type=Path, help="folder for JSON files (default: print)")
    parser.add_argument("--engine", choices=["auto", "gemini", "offline"], default="auto")
    args = parser.parse_args()
    load_dotenv()
    sys.stdout.reconfigure(encoding="utf-8")

    files: list[Path] = []
    for path in args.paths:
        files += sorted(p for p in path.iterdir() if p.suffix.lower() in EXTENSIONS) if path.is_dir() else [path]
    errors = 0
    for path in files:
        try:
            result = run(load_file(path), args.engine)
        except (LoadError, EngineError, OSError) as error:
            print(f"{path.name}: ERROR {error}", file=sys.stderr)
            errors += 1
            continue
        body = result.model_dump_json(indent=2, exclude={"steps"})
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / f"{path.stem}.json").write_text(body + "\n", "utf-8")
            v = result.validation
            print(f"{path.name:28} {v.status:13} {v.passed} pass, {v.warnings} warn, {v.failures} fail  [{result.engine}]")
        else:
            print(body)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
