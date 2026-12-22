"""Load the canonical dataset written by scripts/prepare_dataset.py.

The database seed reads these files, not the raw ones, so it gets exactly
the normalised records that were validated. Before trusting them it checks:

- the manifest exists, has the expected format and schema version, and
  recorded zero validation errors;
- every processed file's SHA-256 matches the manifest (no hand edits, no
  half-written files, no stale file from an older run);
- each file's own schema_version and record count match;
- the combined checksum matches ``processed_dataset_sha256``.

Any problem raises ProcessedDatasetError with a message that says what to
run, instead of seeding questionable data.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.dataset.extract import sha256_of_bytes
from app.dataset.manifest import MANIFEST_FORMAT, PROCESSED_FILE_NAMES
from app.dataset.normalize import SCHEMA_VERSION, CanonicalDataset
from app.dataset.source import PROCESSED_DIR

REGENERATE_HINT = "run: python scripts/prepare_dataset.py"


class ProcessedDatasetError(Exception):
    """The processed dataset is missing, out of date or does not match its manifest."""


@dataclass(frozen=True)
class LoadedDataset:
    dataset: CanonicalDataset
    processed_dataset_sha256: str  # identifies exactly which data was loaded
    source_zip_sha256: str


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProcessedDatasetError(f"{path.name} not found ({REGENERATE_HINT})") from None
    except json.JSONDecodeError as exc:
        raise ProcessedDatasetError(f"{path.name} is not valid JSON ({REGENERATE_HINT})") from exc


def load_processed_dataset(processed_dir: Path = PROCESSED_DIR) -> LoadedDataset:
    manifest = _read_json(processed_dir / "manifest.json")
    if not isinstance(manifest, dict):
        raise ProcessedDatasetError("manifest.json must be a JSON object")
    if manifest.get("manifest_format") != MANIFEST_FORMAT:
        raise ProcessedDatasetError(f"unsupported manifest format ({REGENERATE_HINT})")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ProcessedDatasetError(
            f"processed data has schema {manifest.get('schema_version')!r}, this code needs "
            f"{SCHEMA_VERSION!r} ({REGENERATE_HINT})"
        )
    if manifest.get("validation", {}).get("errors") != 0:
        raise ProcessedDatasetError("the manifest records validation errors; refusing to seed")

    entries = {entry["name"]: entry for entry in manifest.get("processed_files", [])}
    documents: dict[str, list[Any]] = {}
    checksum_lines: list[str] = []
    for name in PROCESSED_FILE_NAMES:
        entry = entries.get(name)
        if entry is None:
            raise ProcessedDatasetError(f"manifest does not list {name} ({REGENERATE_HINT})")
        path = processed_dir / name
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            raise ProcessedDatasetError(f"{name} not found ({REGENERATE_HINT})") from None
        digest = sha256_of_bytes(content)
        if digest != entry["sha256"]:
            raise ProcessedDatasetError(
                f"{name} does not match its checksum in manifest.json: the file was changed "
                f"or is from another run ({REGENERATE_HINT})"
            )
        document = json.loads(content)
        if document.get("schema_version") != SCHEMA_VERSION:
            raise ProcessedDatasetError(f"{name} has the wrong schema_version")
        records = document.get("records")
        if not isinstance(records, list) or len(records) != entry["records"]:
            raise ProcessedDatasetError(f"{name} record count does not match the manifest")
        documents[name] = records
        checksum_lines.append(f"{name} {digest}")

    combined = sha256_of_bytes("\n".join(checksum_lines).encode("utf-8"))
    if combined != manifest.get("processed_dataset_sha256"):
        raise ProcessedDatasetError(f"combined checksum mismatch ({REGENERATE_HINT})")

    try:
        dataset = CanonicalDataset(
            schema_version=SCHEMA_VERSION,
            cities=documents["cities.json"],
            restaurants=documents["restaurants.json"],
            dishes=documents["dishes.json"],
            intents=documents["intents.json"],
        )
    except ValidationError as exc:
        raise ProcessedDatasetError(
            f"processed records do not match schema {SCHEMA_VERSION}: "
            f"{exc.error_count()} problem(s) ({REGENERATE_HINT})"
        ) from exc
    return LoadedDataset(
        dataset=dataset,
        processed_dataset_sha256=combined,
        source_zip_sha256=manifest.get("dataset", {}).get("zip_sha256", ""),
    )
