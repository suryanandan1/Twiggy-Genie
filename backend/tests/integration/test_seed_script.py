"""scripts/seed_database.py end to end: exit codes, dry run, repeat runs.

The script COMMITS, so each test gets its own throwaway SQLite database
instead of the shared test database. The seed logic itself is tested on
both SQLite and PostgreSQL in test_catalog_seed.py.
"""

import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from alembic import command
from sqlalchemy import func, select

from app.core.config import BACKEND_DIR, get_settings
from app.dataset.manifest import prepare_dataset
from app.db.migrations import alembic_config
from app.db.session import create_db_engine
from app.models import Dish, Restaurant
from tests.dataset_factory import small_dataset, write_dataset


def _load_script() -> ModuleType:
    path = BACKEND_DIR / "scripts" / "seed_database.py"
    spec = importlib.util.spec_from_file_location("seed_database", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_script = _load_script()


@pytest.fixture
def database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = f"sqlite:///{(tmp_path / 'seed.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    yield url
    get_settings.cache_clear()


@pytest.fixture
def processed_dir(tmp_path: Path) -> Path:
    raw = write_dataset(tmp_path / "raw", *small_dataset())
    out = tmp_path / "processed"
    assert prepare_dataset(raw, out, expected_checksums=None).ok
    return out


def _counts(url: str) -> tuple[int, int]:
    engine = create_db_engine(url)
    try:
        with engine.connect() as connection:
            restaurants = connection.scalar(select(func.count()).select_from(Restaurant))
            dishes = connection.scalar(select(func.count()).select_from(Dish))
        return restaurants or 0, dishes or 0
    finally:
        engine.dispose()


def test_refuses_an_unmigrated_database(
    database_url: str, processed_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert seed_script.main(["--processed-dir", str(processed_dir)]) == 3
    assert "alembic upgrade head" in capsys.readouterr().out


def test_refuses_a_missing_dataset(
    database_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert seed_script.main(["--processed-dir", str(tmp_path / "nothing")]) == 2
    assert "prepare_dataset.py" in capsys.readouterr().out


def test_seeds_then_reports_nothing_to_do(
    database_url: str, processed_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command.upgrade(alembic_config(database_url), "head")

    assert seed_script.main(["--processed-dir", str(processed_dir)]) == 0
    first = capsys.readouterr().out
    assert "restaurants            2         0          0       2" in first
    assert "dishes                 3         0          0       3" in first
    assert "Committed." in first
    assert _counts(database_url) == (2, 3)

    assert seed_script.main(["--processed-dir", str(processed_dir)]) == 0
    second = capsys.readouterr().out
    assert "restaurants            0         0          2       2" in second
    assert "Already up to date: nothing changed." in second
    assert _counts(database_url) == (2, 3)


def test_dry_run_writes_nothing(
    database_url: str, processed_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command.upgrade(alembic_config(database_url), "head")
    assert seed_script.main(["--processed-dir", str(processed_dir), "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "dishes                 3" in output  # what WOULD be inserted
    assert "Dry run: nothing was written." in output
    assert _counts(database_url) == (0, 0)


def test_production_needs_an_explicit_flag(
    monkeypatch: pytest.MonkeyPatch, processed_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    production = SimpleNamespace(is_production=True)
    monkeypatch.setattr(seed_script, "get_settings", lambda: production)
    assert seed_script.main(["--processed-dir", str(processed_dir)]) == 4
    assert "--allow-production" in capsys.readouterr().out
