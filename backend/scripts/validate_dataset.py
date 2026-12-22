"""Check the raw dataset and print a readable report. Changes nothing.

Usage (from the backend/ folder):

    python scripts/validate_dataset.py            # human-readable report
    python scripts/validate_dataset.py --json     # the same report as JSON
    python scripts/validate_dataset.py --raw-dir PATH

Exit code: 0 when there are no errors (warnings are allowed), 1 when there
is at least one error, 2 when the raw files are missing.

What it checks: pinned checksums, record schemas and types, JSON vs CSV
agreement, counts against the README, duplicate ids, broken references,
missing values, value ranges, coordinates, opening hours, allergen and diet
vocabulary, prompt injections, and the 40 sample intents. The full list of
check codes is in docs/DATASET.md.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make "app" importable

from app.dataset.source import RAW_DIR
from app.dataset.validate import Severity, ValidationReport, validate_dataset

MAX_IDS_SHOWN = 8


def format_report(report: ValidationReport, raw_dir: Path) -> str:
    lines = [f"Dataset validation: {raw_dir}"]
    counts = report.facts.get("counts")
    if counts:
        expected = report.facts["expected_counts"]
        lines.append("Counts (actual / expected):")
        for key, value in counts.items():
            mark = "ok" if value == expected[key] else "MISMATCH"
            lines.append(f"  {key:<12} {value:>5} / {expected[key]:<5} {mark}")
    for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO):
        issues = report.by_severity(severity)
        lines.append(f"{severity.value.upper()}S: {len(issues)}")
        for issue in issues:
            data = issue.to_dict(max_ids=MAX_IDS_SHOWN)
            more = (
                f" ... (+{data['count'] - MAX_IDS_SHOWN})" if data["record_ids_truncated"] else ""
            )
            lines.append(f"  - {issue.code} [{issue.count}]: {issue.message}")
            if data["record_ids"]:
                lines.append(f"      {', '.join(data['record_ids'])}{more}")
    lines.append(f"Result: {report.status.upper()}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help="folder with the raw files")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    report = validate_dataset(args.raw_dir).report
    if args.json:
        payload = {
            "status": report.status,
            "issues": [issue.to_dict() for issue in report.issues],
            "facts": report.facts,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_report(report, args.raw_dir))

    if "missing_files" in report.codes():
        return 2
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
