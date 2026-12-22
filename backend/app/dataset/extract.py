"""Safe ZIP extraction.

``zipfile.extractall`` trusts the archive: an entry named ``../../evil.py``
or ``C:/Windows/...`` would be written outside the target folder ("zip
slip"), symlink entries can point anywhere, and a tiny ZIP can expand to
gigabytes ("zip bomb"). ``safe_extract_zip`` checks every entry BEFORE
writing anything, and refuses the whole archive if one entry looks wrong.
"""

import hashlib
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_ENTRIES = 50
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MiB per file
MAX_TOTAL_BYTES = 50 * 1024 * 1024  # 50 MiB in total
ALLOWED_SUFFIXES = frozenset({".md", ".json", ".csv"})


class UnsafeArchiveError(Exception):
    """The archive contains something we refuse to extract."""


@dataclass(frozen=True)
class ExtractedFile:
    name: str  # file name inside the dataset folder, e.g. "dishes.json"
    path: Path
    size: int
    sha256: str


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_member(info: zipfile.ZipInfo, expected_top_folder: str) -> str | None:
    """Return the member's file name inside the top folder, or None for a
    directory entry. Raise UnsafeArchiveError for anything suspicious."""
    raw_name = info.filename
    if "\\" in raw_name or "\x00" in raw_name:
        raise UnsafeArchiveError(f"illegal characters in entry name: {raw_name!r}")

    path = PurePosixPath(raw_name)
    if path.is_absolute() or (path.parts and ":" in path.parts[0]):
        raise UnsafeArchiveError(f"absolute path in archive: {raw_name!r}")
    # Check the raw text, not path.parts: PurePosixPath silently drops "."
    # and empty segments ("a/./b", "a//b"), which would hide them.
    if any(part in {"", ".", ".."} for part in raw_name.removesuffix("/").split("/")):
        raise UnsafeArchiveError(f"path traversal in archive: {raw_name!r}")

    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise UnsafeArchiveError(f"symbolic link in archive: {raw_name!r}")

    if info.is_dir():
        if path.parts != (expected_top_folder,):
            raise UnsafeArchiveError(f"unexpected folder in archive: {raw_name!r}")
        return None

    if len(path.parts) != 2 or path.parts[0] != expected_top_folder:
        raise UnsafeArchiveError(f"file outside {expected_top_folder}/: {raw_name!r}")
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise UnsafeArchiveError(f"file type not allowed: {raw_name!r}")
    if info.file_size > MAX_FILE_BYTES:
        raise UnsafeArchiveError(f"file too large: {raw_name!r} ({info.file_size} bytes)")
    return path.parts[1]


def safe_extract_zip(
    zip_path: Path,
    destination: Path,
    *,
    expected_top_folder: str,
    expected_files: set[str] | None = None,
) -> list[ExtractedFile]:
    """Extract ``expected_top_folder/*`` from ``zip_path`` into
    ``destination/expected_top_folder/``. Returns what was written."""
    with zipfile.ZipFile(zip_path) as archive:
        members = archive.infolist()
        if len(members) > MAX_ENTRIES:
            raise UnsafeArchiveError(f"too many entries ({len(members)})")

        # Pass 1: check everything before writing anything.
        planned: list[tuple[zipfile.ZipInfo, str]] = []
        total = 0
        seen: set[str] = set()
        for info in members:
            name = _check_member(info, expected_top_folder)
            if name is None:
                continue
            if name.lower() in seen:
                raise UnsafeArchiveError(f"duplicate entry: {info.filename!r}")
            seen.add(name.lower())
            total += info.file_size
            planned.append((info, name))
        if total > MAX_TOTAL_BYTES:
            raise UnsafeArchiveError(f"archive expands to too much data ({total} bytes)")
        if expected_files is not None and {name for _, name in planned} != expected_files:
            found = sorted(name for _, name in planned)
            raise UnsafeArchiveError(
                f"archive contents differ from the expected file list: {found}"
            )

        # Pass 2: write files. Data is read with a hard size cap, in case the
        # sizes declared in the ZIP headers are lies.
        target_dir = destination / expected_top_folder
        target_dir.mkdir(parents=True, exist_ok=True)
        resolved_target = target_dir.resolve()
        written: list[ExtractedFile] = []
        for info, name in planned:
            out_path = (target_dir / name).resolve()
            if out_path.parent != resolved_target:
                raise UnsafeArchiveError(f"entry escapes the target folder: {info.filename!r}")
            with archive.open(info) as source:
                data = source.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES or len(data) != info.file_size:
                raise UnsafeArchiveError(f"entry size mismatch: {info.filename!r}")
            out_path.write_bytes(data)
            written.append(
                ExtractedFile(
                    name=name, path=out_path, size=len(data), sha256=sha256_of_bytes(data)
                )
            )
        return written
