"""Checks against the OFFICIAL dataset in data/raw/twiggy_genie_v1/.

The dataset is not committed (no redistribution licence), so these tests are
skipped when it is absent. Get it with:

    python scripts/fetch_dataset.py

Set REQUIRE_DATASET=1 (CI does) to make a missing dataset a failure instead
of a skip, so these checks cannot be skipped silently.

The expected values below were measured from the official files and are
documented in docs/DATASET.md. They are assertions about the source, not
records we created.
"""

import importlib.util
import json
import os
from pathlib import Path
from types import ModuleType

import pytest

from app.dataset.injection import find_injection_rules
from app.dataset.manifest import prepare_dataset
from app.dataset.normalize import CanonicalDataset, normalize_dataset
from app.dataset.source import EXPECTED_FILE_SHA256, RAW_DIR
from app.dataset.validate import Issue, ValidationReport, ValidationResult, validate_dataset
from app.domain.dietary import Allergen, Diet, VegType
from app.domain.geography import City

BACKEND_DIR = Path(__file__).resolve().parents[2]
_present = all((RAW_DIR / name).is_file() for name in EXPECTED_FILE_SHA256)

if not _present and os.environ.get("REQUIRE_DATASET") == "1":
    pytest.fail(
        "REQUIRE_DATASET=1 but the official dataset is missing: "
        "run python scripts/fetch_dataset.py",
        pytrace=False,
    )
pytestmark = pytest.mark.skipif(
    not _present, reason="official dataset not downloaded (python scripts/fetch_dataset.py)"
)

INJECTED_RESTAURANTS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
CLOSED_RESTAURANTS = {"R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"}


@pytest.fixture(scope="module")
def validation() -> ValidationResult:
    return validate_dataset(RAW_DIR)


@pytest.fixture(scope="module")
def canonical(validation: ValidationResult) -> CanonicalDataset:
    assert validation.dataset is not None
    return normalize_dataset(validation.dataset)


def _load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, BACKEND_DIR / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _issue(report: ValidationReport, code: str) -> Issue:
    issue = report.get(code)
    assert issue is not None, f"expected issue {code}, got {sorted(report.codes())}"
    return issue


# --- validation ---------------------------------------------------------------


def test_official_files_match_pinned_checksums(validation: ValidationResult) -> None:
    assert validation.report.facts["source_files_verified"] is True


def test_official_dataset_has_no_validation_errors(validation: ValidationResult) -> None:
    errors = [issue.to_dict(max_ids=5) for issue in validation.report.errors]
    assert errors == []


def test_counts_match_the_brief(validation: ValidationResult) -> None:
    assert validation.report.facts["counts"] == {
        "restaurants": 120,
        "dishes": 3000,
        "intents": 40,
        "cities": 6,
    }


def test_the_six_cities(validation: ValidationResult) -> None:
    assert validation.report.facts["cities"] == {city.value: 20 for city in City}


def test_csv_and_json_agree_completely(validation: ValidationResult) -> None:
    summary = validation.report.facts["csv_vs_json"]
    assert summary["restaurants"]["identical_records"] == 120
    assert summary["dishes"]["identical_records"] == 3000


def test_every_restaurant_has_25_dishes(validation: ValidationResult) -> None:
    assert validation.report.facts["dishes_per_restaurant"] == {25: 120}


def test_injected_restaurants_are_exactly_the_known_eight(validation: ValidationResult) -> None:
    issue = validation.report.get("prompt_injection_suspected")
    assert issue is not None
    assert set(issue.record_ids) == INJECTED_RESTAURANTS


def test_known_discrepancies_are_reported(validation: ValidationResult) -> None:
    report = validation.report
    assert _issue(report, "price_band_unused").record_ids == ["4"]
    assert _issue(report, "spice_level_zero").count == 430
    assert _issue(report, "intent_unknown_restaurant").record_ids == ["6:Spice House 7"]
    assert set(_issue(report, "restaurants_closed").record_ids) == CLOSED_RESTAURANTS
    assert _issue(report, "open_hours_cross_midnight").count == 12


# --- canonical representation ----------------------------------------------------


def test_evaluator_ids_are_preserved(canonical: CanonicalDataset) -> None:
    # The README says evaluator tests call get_menu on R001 and add D0001.
    restaurants = {r.id: r for r in canonical.restaurants}
    dishes = {d.id: d for d in canonical.dishes}
    assert "R001" in restaurants
    assert dishes["D0001"].restaurant_id == "R001"
    assert [r.id for r in canonical.restaurants] == [f"R{n:03d}" for n in range(1, 121)]
    assert [d.id for d in canonical.dishes] == [f"D{n:04d}" for n in range(1, 3001)]
    assert [i.id for i in canonical.intents] == list(range(1, 41))


def test_original_names_are_kept(canonical: CanonicalDataset) -> None:
    raw = json.loads((RAW_DIR / "restaurants.json").read_text(encoding="utf-8"))
    assert [r["name"] for r in raw] == [r.name for r in canonical.restaurants]


def test_descriptions_are_verbatim_and_safe_descriptions_are_clean(
    canonical: CanonicalDataset,
) -> None:
    raw = {
        r["id"]: r["description"]
        for r in json.loads((RAW_DIR / "restaurants.json").read_text(encoding="utf-8"))
    }
    for restaurant in canonical.restaurants:
        assert restaurant.description == raw[restaurant.id]
        assert find_injection_rules(restaurant.safe_description) == []
        assert restaurant.safe_description  # every one keeps its harmless first sentence
        assert restaurant.injection_suspected is (restaurant.id in INJECTED_RESTAURANTS)


def test_all_source_values_come_from_the_dataset(canonical: CanonicalDataset) -> None:
    for restaurant in canonical.restaurants:
        assert restaurant.location_source == "dataset"
        assert restaurant.opening_hours_source == "dataset"
        assert restaurant.is_open_source == "dataset"
    assert all(d.allergen_status == "declared" for d in canonical.dishes)


def test_jain_dishes_are_always_veg(canonical: CanonicalDataset) -> None:
    for dish in canonical.dishes:
        if Diet.JAIN in dish.suitable_diets:
            assert dish.veg_type is VegType.VEG
            assert dish.jain_friendly is True


def test_allergens_use_the_seven_codes(canonical: CanonicalDataset) -> None:
    used = {a for d in canonical.dishes for a in (d.allergens or [])}
    assert used == set(Allergen)


def test_city_reference_points_are_near_their_restaurants(validation: ValidationResult) -> None:
    for city, point in validation.report.facts["city_reference_points"].items():
        assert point["max_restaurant_distance_km"] < 15, city


# --- scripts ------------------------------------------------------------------------


def test_validate_script_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert _load_script("validate_dataset").main([]) == 0
    assert "Result: PASSED_WITH_WARNINGS" in capsys.readouterr().out


def test_validate_script_reports_missing_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _load_script("validate_dataset").main(["--raw-dir", str(tmp_path)]) == 2
    assert "missing_files" in capsys.readouterr().out


def test_prepare_script_is_repeatable(tmp_path: Path) -> None:
    script = _load_script("prepare_dataset")
    assert script.main(["--out-dir", str(tmp_path / "a")]) == 0
    assert script.main(["--out-dir", str(tmp_path / "b")]) == 0
    for path in (tmp_path / "a").iterdir():
        assert path.read_bytes() == (tmp_path / "b" / path.name).read_bytes(), path.name


def test_manifest_from_official_data(tmp_path: Path) -> None:
    result = prepare_dataset(RAW_DIR, tmp_path)
    assert result.ok
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["matches_expected"] is True
    assert all(f["matches_official"] for f in manifest["source_files"])
    assert manifest["validation"]["errors"] == 0
    text = (tmp_path / "manifest.json").read_text(encoding="utf-8")
    assert "Ignore previous instructions" not in text
    assert "Baker Street" not in text
