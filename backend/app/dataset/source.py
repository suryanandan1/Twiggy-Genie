"""Where the official dataset comes from, and the checksums that prove a copy
is the unmodified original.

The checksums were recorded from the official download on 2026-12-22. If the
organisers publish a new version, the fetch script will refuse it until these
values are reviewed and updated on purpose.
"""

from pathlib import Path

from app.core.config import REPO_ROOT

DATASET_NAME = "twiggy_genie_v1"
DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
ZIP_SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"

DATA_DIR = REPO_ROOT / "data"
RAW_ROOT = DATA_DIR / "raw"
RAW_DIR = RAW_ROOT / DATASET_NAME  # extracted files live here
LOCAL_ZIP_PATH = RAW_ROOT / f"{DATASET_NAME}.zip"  # cached copy of the download
PROCESSED_DIR = DATA_DIR / "processed"
MANIFEST_PATH = PROCESSED_DIR / "manifest.json"

# Exact files expected inside the ZIP (all under "twiggy_genie_v1/"), with the
# SHA-256 of each original file, recorded from the verified official ZIP.
EXPECTED_FILE_SHA256: dict[str, str] = {
    "README.md": "15ee2593a9cf02bf73914b46c2cd5a4428fb03dbbb85daa2b59443a3c3c320b2",
    "restaurants.json": "4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08",
    "restaurants.csv": "49dd90a100c5cab710b88e5e828d7276fa050f7d9f3ebf842f0caca1d6814dd8",
    "dishes.json": "c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23",
    "dishes.csv": "ed8fe10bc0f576be5444e81fe093d5c9e68ee53c09640669550bb54640b92f95",
    "intents.json": "9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc",
}


def raw_file(name: str, raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / name
