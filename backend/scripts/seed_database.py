"""Import the official restaurants and dishes into the database.

Usage (from the backend/ folder, after "alembic upgrade head"):

    python scripts/seed_database.py               # seed the DATABASE_URL database
    python scripts/seed_database.py --dry-run     # show what would change, write nothing
    python scripts/seed_database.py --processed-dir PATH

It reads the canonical files from data/processed/ (run fetch_dataset.py and
prepare_dataset.py first) after checking them against manifest.json.
Running it again is safe: it only inserts missing rows and updates rows
whose dataset values changed, and it never touches users, carts or orders.

Exit codes:
  0  done (or dry run finished)
  1  the database refused the data (nothing was written)
  2  processed dataset missing or invalid
  3  database schema is not at the latest migration
  4  refused: APP_ENV=production without --allow-production
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make "app" importable

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.dataset.processed import ProcessedDatasetError, load_processed_dataset
from app.dataset.source import PROCESSED_DIR
from app.db.migrations import current_revision, head_revision
from app.db.session import create_db_engine
from app.services.catalog_seed import SeedError, SeedReport, seed_catalog


def format_report(report: SeedReport) -> str:
    lines = [
        f"{'table':<14}{'inserted':>10}{'updated':>10}{'unchanged':>11}{'total':>8}",
        *(
            f"{name:<14}{counts.inserted:>10}{counts.updated:>10}{counts.unchanged:>11}"
            f"{counts.total:>8}"
            for name, counts in (("restaurants", report.restaurants), ("dishes", report.dishes))
        ),
        f"dish allergen rows: {report.allergen_rows_inserted} inserted, "
        f"{report.allergen_rows_deleted} deleted",
    ]
    if report.restaurants_not_in_dataset or report.dishes_not_in_dataset:
        lines.append(
            "In the database but not in the dataset (left untouched): "
            f"{len(report.restaurants_not_in_dataset)} restaurants, "
            f"{len(report.dishes_not_in_dataset)} dishes"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--dry-run", action="store_true", help="roll back instead of committing")
    parser.add_argument(
        "--allow-production", action="store_true", help="required when APP_ENV=production"
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.is_production and not args.allow_production:
        print("Refusing to seed a production database without --allow-production.")
        return 4

    try:
        loaded = load_processed_dataset(args.processed_dir)
    except ProcessedDatasetError as exc:
        print(f"Processed dataset problem: {exc}")
        return 2

    print(f"Database: {settings.safe_database_description}")
    print(f"Dataset:  {loaded.processed_dataset_sha256[:16]}... (processed_dataset_sha256)")
    engine = create_db_engine(settings.database_url.get_secret_value())
    try:
        try:
            at, head = current_revision(engine), head_revision()
        except OperationalError:
            print("Cannot connect to the database.")
            return 3
        if at != head:
            print(f"Database schema is at {at!r}, latest is {head!r}. Run: alembic upgrade head")
            return 3

        with Session(engine) as session:
            try:
                report = seed_catalog(session, loaded.dataset)
            except (IntegrityError, SeedError) as exc:
                session.rollback()
                print(f"Seeding failed and was rolled back: {type(exc).__name__}: {exc}")
                return 1
            if args.dry_run:
                session.rollback()
            else:
                session.commit()
    finally:
        engine.dispose()

    print(format_report(report))
    if args.dry_run:
        print("Dry run: nothing was written.")
    elif report.changed_anything:
        print("Committed.")
    else:
        print("Already up to date: nothing changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
