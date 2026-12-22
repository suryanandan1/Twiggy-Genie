"""Get the official dataset into data/raw/, verified and safely extracted.

Usage (from the backend/ folder):

    python scripts/fetch_dataset.py              # reuse data/raw/twiggy_genie_v1.zip or download it
    python scripts/fetch_dataset.py --zip PATH   # use a ZIP you already have
    python scripts/fetch_dataset.py --force      # extract again even if the files are present

Steps:
1. Find the ZIP: --zip, else the cached copy in data/raw/, else download it.
2. Refuse it unless its SHA-256 equals the pinned official checksum.
3. Extract it with safe_extract_zip (no path traversal, links or zip bombs).
4. Check every extracted file against its pinned SHA-256.

The raw files are not committed to Git (no redistribution licence was
found), so this script is how every machine, including CI, gets them.
"""

import argparse
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make "app" importable

from app.dataset.extract import (
    MAX_FILE_BYTES,
    UnsafeArchiveError,
    safe_extract_zip,
    sha256_of_file,
)
from app.dataset.source import (
    DATASET_NAME,
    DATASET_URL,
    EXPECTED_FILE_SHA256,
    LOCAL_ZIP_PATH,
    RAW_DIR,
    RAW_ROOT,
    ZIP_SHA256,
)

DOWNLOAD_TIMEOUT_SECONDS = 60


def download(url: str, destination: Path) -> None:
    if not url.startswith("https://"):
        raise ValueError("refusing to download over plain HTTP")
    request = urllib.request.Request(url, headers={"User-Agent": "twiggy-genie-dataset-fetch"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:  # noqa: S310
        data = response.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("download is larger than expected; refusing it")
    destination.write_bytes(data)


def raw_files_are_verified() -> bool:
    for name, expected in EXPECTED_FILE_SHA256.items():
        path = RAW_DIR / name
        if not path.is_file() or sha256_of_file(path) != expected:
            return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--zip", type=Path, help="path to a local copy of the official ZIP")
    parser.add_argument("--force", action="store_true", help="extract even if files exist")
    args = parser.parse_args(argv)

    if not args.force and raw_files_are_verified():
        print(f"OK: {RAW_DIR} already holds the verified original files. Nothing to do.")
        return 0

    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="twiggy-dataset-") as temp_dir:
        if args.zip:
            zip_path = args.zip
            print(f"Using the ZIP you supplied: {zip_path}")
        elif LOCAL_ZIP_PATH.is_file():
            zip_path = LOCAL_ZIP_PATH
            print(f"Using the cached ZIP: {zip_path}")
        else:
            zip_path = Path(temp_dir) / f"{DATASET_NAME}.zip"
            print(f"Downloading {DATASET_URL} ...")
            download(DATASET_URL, zip_path)

        actual = sha256_of_file(zip_path)
        if actual != ZIP_SHA256:
            print(
                "ERROR: the ZIP's SHA-256 does not match the official dataset.\n"
                f"  expected {ZIP_SHA256}\n  actual   {actual}\n"
                "Nothing was extracted. If the organisers published a new version,\n"
                "review it and update the checksums in app/dataset/source.py on purpose.",
                file=sys.stderr,
            )
            return 1
        print("ZIP checksum matches the official dataset.")

        if zip_path.resolve() != LOCAL_ZIP_PATH.resolve():
            shutil.copyfile(zip_path, LOCAL_ZIP_PATH)

        try:
            extracted = safe_extract_zip(
                LOCAL_ZIP_PATH,
                RAW_ROOT,
                expected_top_folder=DATASET_NAME,
                expected_files=set(EXPECTED_FILE_SHA256),
            )
        except UnsafeArchiveError as exc:
            print(f"ERROR: refusing to extract the archive: {exc}", file=sys.stderr)
            return 1

    mismatched = [f.name for f in extracted if f.sha256 != EXPECTED_FILE_SHA256[f.name]]
    for file in sorted(extracted, key=lambda f: f.name):
        print(f"  extracted {file.name:<18} {file.size:>8} bytes  sha256 {file.sha256[:16]}...")
    if mismatched:
        print(f"ERROR: checksum mismatch for {mismatched}", file=sys.stderr)
        return 1
    print(f"OK: {len(extracted)} files extracted to {RAW_DIR} and verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
