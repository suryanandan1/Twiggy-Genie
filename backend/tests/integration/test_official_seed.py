"""Seeding the OFFICIAL dataset: 120 restaurants and 3,000 dishes, twice.

Skipped when the dataset has not been downloaded (it is not committed);
REQUIRE_DATASET=1 (CI) turns the skip into a failure. The processed files
are prepared fresh into a temporary folder, so the test does not depend on
what is currently in data/processed/.
"""

import json
import os
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dataset.manifest import prepare_dataset
from app.dataset.processed import LoadedDataset, load_processed_dataset
from app.dataset.source import EXPECTED_FILE_SHA256, MANIFEST_PATH, RAW_DIR
from app.models import Dish, DishAllergen, Restaurant
from app.services.catalog_seed import seed_catalog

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

# Measured from the official files (docs/DATASET.md), not invented here.
INJECTED_RESTAURANTS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
CLOSED_RESTAURANTS = {"R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"}


@pytest.fixture(scope="module")
def official(tmp_path_factory: pytest.TempPathFactory) -> LoadedDataset:
    out: Path = tmp_path_factory.mktemp("processed")
    assert prepare_dataset(RAW_DIR, out).ok
    return load_processed_dataset(out)


def test_processed_data_matches_the_committed_manifest(official: LoadedDataset) -> None:
    committed = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert official.processed_dataset_sha256 == committed["processed_dataset_sha256"]


def test_official_seed_is_complete_exact_and_repeatable(
    db_session: Session, official: LoadedDataset
) -> None:
    dataset = official.dataset
    first = seed_catalog(db_session, dataset)

    assert (first.restaurants.inserted, first.restaurants.updated) == (120, 0)
    assert (first.dishes.inserted, first.dishes.updated) == (3000, 0)
    declared_allergens = sum(len(d.allergens or []) for d in dataset.dishes)
    assert first.allergen_rows_inserted == declared_allergens

    # Official ids preserved, nothing extra.
    restaurant_ids = set(db_session.scalars(select(Restaurant.id)))
    dish_ids = set(db_session.scalars(select(Dish.id)))
    assert restaurant_ids == {f"R{n:03d}" for n in range(1, 121)}
    assert dish_ids == {f"D{n:04d}" for n in range(1, 3001)}
    assert db_session.scalar(select(func.count()).select_from(DishAllergen)) == declared_allergens

    # Prices: whole rupees -> exact paise, for every dish.
    rows = db_session.execute(select(Dish.id, Dish.price_paise))
    stored_prices = {row.id: row.price_paise for row in rows}
    assert stored_prices == {d.id: d.price * 100 for d in dataset.dishes}

    # Safety-relevant flags survive the import.
    injected = set(db_session.scalars(select(Restaurant.id).where(Restaurant.injection_suspected)))
    closed = set(db_session.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(False))))
    assert injected == INJECTED_RESTAURANTS
    assert closed == CLOSED_RESTAURANTS

    # Second run: nothing to do.
    db_session.expire_all()
    second = seed_catalog(db_session, dataset)
    assert (second.restaurants.inserted, second.restaurants.updated) == (0, 0)
    assert (second.dishes.inserted, second.dishes.updated) == (0, 0)
    assert (second.restaurants.unchanged, second.dishes.unchanged) == (120, 3000)
    assert not second.changed_anything
