"""Write the processed dataset and its manifest.

``prepare_dataset`` is the whole "prepare" step:

1. validate the raw files (``validate.py``);
2. stop if there is any error;
3. build the canonical dataset (``normalize.py``);
4. write ``cities.json``, ``restaurants.json``, ``dishes.json`` and
   ``intents.json`` to ``data/processed/``;
5. write ``manifest.json`` with counts, checksums, the schema version, the
   validation results and the policies that were applied.

The output is **deterministic**: the same input always gives byte-identical
files (no timestamps, sorted records, fixed JSON formatting). This makes the
checksums meaningful and lets a test prove the step is repeatable.

The manifest holds ids, counts and rule names only, never restaurant
descriptions, so it can be committed even though the dataset itself is not.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.dataset.extract import sha256_of_bytes, sha256_of_file
from app.dataset.normalize import POLICIES, SCHEMA_VERSION, CanonicalDataset, normalize_dataset
from app.dataset.source import DATASET_NAME, DATASET_URL, EXPECTED_FILE_SHA256, ZIP_SHA256
from app.dataset.validate import ValidationReport, validate_dataset

MANIFEST_FORMAT = 1
MAX_IDS_PER_ISSUE = 25
PROCESSED_FILE_NAMES = ("cities.json", "restaurants.json", "dishes.json", "intents.json")

# What the source does not provide (or provides differently from the README).
# Kept here so it lands in the manifest; explained in docs/DATASET.md.
SOURCE_GAPS: list[dict[str, str]] = [
    {
        "field": "user / delivery address and its coordinates",
        "status": "not in dataset",
        "handling": "P05 city reference point until users save an address (accounts phase)",
    },
    {
        "field": "travel speed or road distance for the ETA",
        "status": "not in dataset",
        "handling": "README defines ETA = prep_minutes + travel time; the speed model is a "
        "documented policy of the catalogue and orders phase",
    },
    {
        "field": "delivery fee, taxes, packaging charges, minimum order value",
        "status": "not in dataset",
        "handling": "not invented; totals are the sum of dish prices unless a later "
        "decision says otherwise",
    },
    {
        "field": "dish description, ingredients, images, portion size, stock",
        "status": "not in dataset",
        "handling": "not invented; allergens and veg_type are the only safety data",
    },
    {
        "field": "restaurant address, phone, delivery radius",
        "status": "not in dataset",
        "handling": "not invented",
    },
    {
        "field": "allergens other than the 7 tracked (fish, sesame, mustard, ...)",
        "status": "not tracked",
        "handling": "P12 such allergies cannot be checked; never confirmed safe",
    },
    {
        "field": "vegan flag",
        "status": "not in dataset",
        "handling": "vegan is rejected as an unsupported diet",
    },
    {
        "field": "time zone of open_hours",
        "status": "not stated",
        "handling": "read as IST (every city is in India)",
    },
    {
        "field": "meaning of spice_level 0",
        "status": "README says 1-5; data uses 0-5",
        "handling": "P14 kept as 0 = not spicy",
    },
    {
        "field": "price_band 4",
        "status": "allowed by README, never used",
        "handling": "nothing to do",
    },
    {
        "field": "eggetarian profile in the sample intents",
        "status": "none of the 40 intents uses it",
        "handling": "supported by the code and covered by tests instead",
    },
]


@dataclass
class PrepareResult:
    report: ValidationReport
    written: list[Path]  # empty when validation failed

    @property
    def ok(self) -> bool:
        return not self.report.errors


def to_json_bytes(data: Any) -> bytes:
    """Fixed formatting so equal data always gives equal bytes."""
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _write_atomic(path: Path, content: bytes) -> None:
    """Write to a temporary file, then rename it into place, so a crash never
    leaves a half-written file behind."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def _processed_payloads(dataset: CanonicalDataset) -> dict[str, tuple[bytes, int]]:
    groups: dict[str, list[BaseModel]] = {
        "cities.json": list(dataset.cities),
        "restaurants.json": list(dataset.restaurants),
        "dishes.json": list(dataset.dishes),
        "intents.json": list(dataset.intents),
    }
    payloads: dict[str, tuple[bytes, int]] = {}
    for name, records in groups.items():
        document = {
            "schema_version": dataset.schema_version,
            "records": [record.model_dump(mode="json") for record in records],
        }
        payloads[name] = (to_json_bytes(document), len(records))
    return payloads


def build_manifest(
    raw_dir: Path, report: ValidationReport, payloads: dict[str, tuple[bytes, int]]
) -> dict[str, Any]:
    source_files = [
        {
            "name": name,
            "bytes": (raw_dir / name).stat().st_size,
            "sha256": sha256_of_file(raw_dir / name),
            "matches_official": sha256_of_file(raw_dir / name) == expected,
        }
        for name, expected in EXPECTED_FILE_SHA256.items()
    ]
    processed_files = [
        {"name": name, "bytes": len(content), "records": count, "sha256": sha256_of_bytes(content)}
        for name, (content, count) in payloads.items()
    ]
    # One checksum for the whole processed dataset: hash of "name sha256" lines.
    combined = "\n".join(f"{f['name']} {f['sha256']}" for f in processed_files)

    actual = report.facts.get("counts", {})
    expected = report.facts.get("expected_counts", {})
    return {
        "manifest_format": MANIFEST_FORMAT,
        "schema_version": SCHEMA_VERSION,
        "dataset": {
            "name": DATASET_NAME,
            "source_url": DATASET_URL,
            "zip_sha256": ZIP_SHA256,
            "license": "No licence or redistribution terms in the dataset README. Raw and "
            "processed data are not committed; run backend/scripts/fetch_dataset.py.",
        },
        "source_files": source_files,
        "processed_files": processed_files,
        "processed_dataset_sha256": sha256_of_bytes(combined.encode("utf-8")),
        "counts": {
            "expected": expected,
            "actual": actual,
            "matches_expected": actual == expected,
        },
        "validation": {
            "status": report.status,
            "errors": len(report.errors),
            "warnings": len(report.warnings),
            "infos": len(report.infos),
            "issues": [issue.to_dict(max_ids=MAX_IDS_PER_ISSUE) for issue in report.issues],
        },
        "facts": report.facts,
        "policies": POLICIES,
        "source_gaps": SOURCE_GAPS,
    }


def prepare_dataset(
    raw_dir: Path,
    out_dir: Path,
    expected_checksums: Mapping[str, str] | None = EXPECTED_FILE_SHA256,
) -> PrepareResult:
    """Validate, normalise and write. ``expected_checksums=None`` is for tests
    with synthetic data only."""
    result = validate_dataset(raw_dir, expected_checksums)
    report = result.report
    if report.errors or result.dataset is None:
        return PrepareResult(report, [])

    dataset = normalize_dataset(result.dataset)
    payloads = _processed_payloads(dataset)
    manifest = build_manifest(raw_dir, report, payloads)

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, (content, _count) in payloads.items():
        _write_atomic(out_dir / name, content)
        written.append(out_dir / name)
    # The manifest goes last: if it exists, the files it describes exist too.
    _write_atomic(out_dir / "manifest.json", to_json_bytes(manifest))
    written.append(out_dir / "manifest.json")
    return PrepareResult(report, written)
