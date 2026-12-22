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

from app.core.config import Settings
from app.core.rate_limit import RateLimiters
from app.dataset.manifest import prepare_dataset
from app.dataset.processed import LoadedDataset, load_processed_dataset
from app.dataset.source import EXPECTED_FILE_SHA256, MANIFEST_PATH, RAW_DIR
from app.models import Dish, DishAllergen, Restaurant, User
from app.schemas.eval import EvalTokenRequest
from app.services import profile_service
from app.services.auth_service import user_from_token
from app.services.catalog_seed import seed_catalog
from app.services.eval_service import create_eval_user_token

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


def test_every_official_intent_profile_gets_an_eval_user(
    db_session: Session, official: LoadedDataset, settings: Settings
) -> None:
    """The 40 official profiles, exactly as the raw file has them, are accepted
    by POST /api/eval/token's service, and each user's delivery location is
    the same reference point as the dataset pipeline's cities.json."""
    seed_catalog(db_session, official.dataset)
    raw_intents = json.loads((RAW_DIR / "intents.json").read_text(encoding="utf-8"))
    references = {c.name: (c.reference_lat, c.reference_lng) for c in official.dataset.cities}
    limiters = RateLimiters.from_settings(settings)

    for intent in raw_intents:
        request = EvalTokenRequest.model_validate(intent["profile"])
        token = create_eval_user_token(
            db_session, request, settings, limiters, f"ip-{intent['id']}"
        )
        user = user_from_token(db_session, token.token, settings)
        address = profile_service.default_address(user)
        assert address is not None
        assert (address.lat, address.lng) == references[request.city], intent["id"]
        assert user.profile is not None
        assert user.profile.diet is request.diet

    eval_users = select(func.count()).select_from(User).where(User.account_type == "eval")
    assert db_session.scalar(eval_users) == len(raw_intents) == 40
