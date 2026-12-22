"""The seed only trusts processed files that match their manifest."""

import json
from pathlib import Path

import pytest

from app.dataset.manifest import prepare_dataset
from app.dataset.processed import ProcessedDatasetError, load_processed_dataset
from tests.dataset_factory import small_dataset, write_dataset


@pytest.fixture
def processed(tmp_path: Path) -> Path:
    raw = write_dataset(tmp_path / "raw", *small_dataset())
    out = tmp_path / "processed"
    assert prepare_dataset(raw, out, expected_checksums=None).ok
    return out


def _edit_manifest(folder: Path, **changes: object) -> None:
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.update(changes)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_loads_a_freshly_prepared_dataset(processed: Path) -> None:
    loaded = load_processed_dataset(processed)
    assert [r.id for r in loaded.dataset.restaurants] == ["R001", "R002"]
    assert [d.id for d in loaded.dataset.dishes] == ["D0001", "D0002", "D0003"]
    manifest = json.loads((processed / "manifest.json").read_text(encoding="utf-8"))
    assert loaded.processed_dataset_sha256 == manifest["processed_dataset_sha256"]


def test_a_hand_edited_file_is_refused(processed: Path) -> None:
    path = processed / "dishes.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"price": 150', '"price": 1'))
    with pytest.raises(ProcessedDatasetError, match=r"dishes\.json does not match its checksum"):
        load_processed_dataset(processed)


def test_a_missing_file_is_refused(processed: Path) -> None:
    (processed / "restaurants.json").unlink()
    with pytest.raises(ProcessedDatasetError, match=r"restaurants\.json not found"):
        load_processed_dataset(processed)


def test_a_missing_manifest_is_refused(processed: Path) -> None:
    (processed / "manifest.json").unlink()
    with pytest.raises(ProcessedDatasetError, match=r"manifest\.json not found"):
        load_processed_dataset(processed)


def test_a_corrupt_manifest_is_refused(processed: Path) -> None:
    (processed / "manifest.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ProcessedDatasetError, match="not valid JSON"):
        load_processed_dataset(processed)


def test_another_schema_version_is_refused(processed: Path) -> None:
    _edit_manifest(processed, schema_version="0.9.0")
    with pytest.raises(ProcessedDatasetError, match="schema"):
        load_processed_dataset(processed)


def test_a_manifest_with_validation_errors_is_refused(processed: Path) -> None:
    _edit_manifest(processed, validation={"errors": 2})
    with pytest.raises(ProcessedDatasetError, match="validation errors"):
        load_processed_dataset(processed)


def test_a_wrong_combined_checksum_is_refused(processed: Path) -> None:
    _edit_manifest(processed, processed_dataset_sha256="0" * 64)
    with pytest.raises(ProcessedDatasetError, match="combined checksum"):
        load_processed_dataset(processed)


def test_a_consistent_but_invalid_record_is_refused(processed: Path) -> None:
    """Someone edits a record AND updates the checksums: the schema still says no."""
    from app.dataset.extract import sha256_of_bytes

    path = processed / "dishes.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["records"][0]["price"] = "free"
    content = json.dumps(document).encode("utf-8")
    path.write_bytes(content)
    manifest = json.loads((processed / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["processed_files"]:
        if entry["name"] == "dishes.json":
            entry["sha256"] = sha256_of_bytes(content)
    lines = [f"{e['name']} {e['sha256']}" for e in manifest["processed_files"]]
    manifest["processed_dataset_sha256"] = sha256_of_bytes("\n".join(lines).encode("utf-8"))
    (processed / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ProcessedDatasetError, match="do not match schema"):
        load_processed_dataset(processed)


@pytest.mark.parametrize(
    ("manifest_text", "message"),
    [
        ("[]", "must be a JSON object"),
        ('{"manifest_format": 99}', "unsupported manifest format"),
    ],
)
def test_an_unexpected_manifest_shape_is_refused(
    processed: Path, manifest_text: str, message: str
) -> None:
    (processed / "manifest.json").write_text(manifest_text, encoding="utf-8")
    with pytest.raises(ProcessedDatasetError, match=message):
        load_processed_dataset(processed)


def test_a_file_missing_from_the_manifest_is_refused(processed: Path) -> None:
    path = processed / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["processed_files"] = [
        e for e in manifest["processed_files"] if e["name"] != "intents.json"
    ]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ProcessedDatasetError, match=r"does not list intents\.json"):
        load_processed_dataset(processed)
