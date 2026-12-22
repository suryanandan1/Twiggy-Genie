"""Validate the raw dataset, then write the canonical (normalised) files and
data/processed/manifest.json.

Usage (from the backend/ folder):

    python scripts/prepare_dataset.py
    python scripts/prepare_dataset.py --raw-dir PATH --out-dir PATH

Nothing is written if validation finds an error (exit code 1). Missing raw
files give exit code 2: run scripts/fetch_dataset.py first.

Running it twice on the same input produces byte-identical output.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make "app" importable

from app.dataset.manifest import prepare_dataset
from app.dataset.source import PROCESSED_DIR, RAW_DIR
from app.dataset.validate import Severity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help="folder with the raw files")
    parser.add_argument("--out-dir", type=Path, default=PROCESSED_DIR, help="output folder")
    args = parser.parse_args(argv)

    result = prepare_dataset(args.raw_dir, args.out_dir)
    report = result.report
    if "missing_files" in report.codes():
        print("Raw dataset not found. Run: python scripts/fetch_dataset.py")
        return 2
    if not result.ok:
        print("Validation failed; nothing was written. Errors:")
        for issue in report.by_severity(Severity.ERROR):
            print(f"  - {issue.code} [{issue.count}]: {issue.message}")
        print("Run scripts/validate_dataset.py for the full report.")
        return 1

    print(
        f"Validation: {report.status} ({len(report.errors)} errors, "
        f"{len(report.warnings)} warnings, {len(report.infos)} infos)"
    )
    for path in result.written:
        print(f"  wrote {path} ({path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
