"""Attacks on ZIP extraction: zip slip, absolute paths, links, bombs, and
unexpected files. The archive is refused as a whole, and nothing is written."""

import stat
import zipfile
from pathlib import Path

import pytest

from app.dataset import extract
from app.dataset.extract import UnsafeArchiveError, safe_extract_zip

TOP = "dataset_v1"
GOOD_FILES = {"README.md": b"# readme\n", "data.json": b"[]\n", "data.csv": b"id\n"}


def _make_zip(path: Path, entries: list[tuple[str | zipfile.ZipInfo, bytes]]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{TOP}/", b"")
        for name, data in entries:
            archive.writestr(name, data)
    return path


def _good_entries() -> list[tuple[str | zipfile.ZipInfo, bytes]]:
    return [(f"{TOP}/{name}", data) for name, data in GOOD_FILES.items()]


def _assert_nothing_written(destination: Path) -> None:
    assert not destination.exists() or not any(destination.rglob("*"))


def test_valid_archive_is_extracted_with_checksums(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "ok.zip", _good_entries())
    out = tmp_path / "out"
    written = safe_extract_zip(
        archive, out, expected_top_folder=TOP, expected_files=set(GOOD_FILES)
    )
    assert {f.name for f in written} == set(GOOD_FILES)
    for file in written:
        assert file.path == (out / TOP / file.name).resolve()
        assert file.path.read_bytes() == GOOD_FILES[file.name]
        assert file.sha256 == extract.sha256_of_bytes(GOOD_FILES[file.name])


@pytest.mark.parametrize(
    "evil_name",
    [
        "../evil.json",  # zip slip
        f"{TOP}/../../evil.json",
        f"{TOP}/./data2.json",
        "/etc/evil.json",  # absolute POSIX path
        "C:/Windows/evil.json",  # Windows drive
        f"{TOP}\\..\\evil.json",  # backslash separators
        f"{TOP}/sub/evil.json",  # nested folder
        "other_folder/evil.json",  # outside the expected top folder
        f"{TOP}/evil.py",  # file type not allowed
        f"{TOP}/evil.exe",
    ],
)
def test_dangerous_entry_names_are_refused(tmp_path: Path, evil_name: str) -> None:
    archive = _make_zip(tmp_path / "evil.zip", [*_good_entries(), (evil_name, b"x")])
    out = tmp_path / "out"
    with pytest.raises(UnsafeArchiveError):
        safe_extract_zip(archive, out, expected_top_folder=TOP)
    _assert_nothing_written(out)
    assert not (tmp_path / "evil.json").exists()


def test_symlink_entry_is_refused(tmp_path: Path) -> None:
    link = zipfile.ZipInfo(f"{TOP}/link.json")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    archive = _make_zip(tmp_path / "link.zip", [*_good_entries(), (link, b"/etc/passwd")])
    with pytest.raises(UnsafeArchiveError, match="symbolic link"):
        safe_extract_zip(archive, tmp_path / "out", expected_top_folder=TOP)
    _assert_nothing_written(tmp_path / "out")


def test_oversized_file_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_FILE_BYTES", 100)
    archive = _make_zip(tmp_path / "big.zip", [(f"{TOP}/big.json", b"0" * 101)])
    with pytest.raises(UnsafeArchiveError, match="too large"):
        safe_extract_zip(archive, tmp_path / "out", expected_top_folder=TOP)


def test_zip_bomb_total_size_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_TOTAL_BYTES", 150)
    entries: list[tuple[str | zipfile.ZipInfo, bytes]] = [
        (f"{TOP}/a.json", b"0" * 100),
        (f"{TOP}/b.json", b"0" * 100),
    ]
    archive = _make_zip(tmp_path / "bomb.zip", entries)
    with pytest.raises(UnsafeArchiveError, match="too much data"):
        safe_extract_zip(archive, tmp_path / "out", expected_top_folder=TOP)
    _assert_nothing_written(tmp_path / "out")


def test_too_many_entries_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_ENTRIES", 2)
    archive = _make_zip(tmp_path / "many.zip", _good_entries())
    with pytest.raises(UnsafeArchiveError, match="too many entries"):
        safe_extract_zip(archive, tmp_path / "out", expected_top_folder=TOP)


def test_duplicate_entries_differing_only_in_case_are_refused(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "dup.zip", [*_good_entries(), (f"{TOP}/DATA.json", b"[1]")])
    with pytest.raises(UnsafeArchiveError, match="duplicate"):
        safe_extract_zip(archive, tmp_path / "out", expected_top_folder=TOP)


def test_unexpected_file_list_is_refused(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "extra.zip", [*_good_entries(), (f"{TOP}/extra.md", b"")])
    with pytest.raises(UnsafeArchiveError, match="expected file list"):
        safe_extract_zip(
            archive, tmp_path / "out", expected_top_folder=TOP, expected_files=set(GOOD_FILES)
        )
    _assert_nothing_written(tmp_path / "out")


def test_missing_expected_file_is_refused(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "missing.zip", _good_entries()[:1])
    with pytest.raises(UnsafeArchiveError, match="expected file list"):
        safe_extract_zip(
            archive, tmp_path / "out", expected_top_folder=TOP, expected_files=set(GOOD_FILES)
        )
