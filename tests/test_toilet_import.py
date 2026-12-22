"""Exercise the real workbook schema and fail-closed import behavior."""

import subprocess
import sys
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook
from pydantic import ValidationError

from kyoshift.adapters.kyoto_toilets import load_snapshot, parse_workbook

HEADERS = [
    "施設名",
    "施設名よみがな",
    "公衆トイレマップ番号",
    "行政区",
    "所在地",
    "経度",
    "緯度",
    "開放時間",
    "ベビー\n対応",
    "オストメイト\n対応",
    "車いす\n対応",
]
ROW: list[object] = [
    "検証用トイレ",
    "けんしょう",
    "Ａ－１",
    "下京区",
    "検証町",
    135.75,
    35,
    "午前6時から午後6時（季節による）",
    "○",
    "×",
    None,
]
NOW = datetime(2026, 12, 22, tzinfo=UTC)


def workbook_bytes(rows: list[list[object]], *, headers: list[str] = HEADERS) -> bytes:
    workbook = Workbook()
    legacy = workbook.active
    assert legacy is not None
    legacy.title = "公衆トイレ（前）"
    legacy.append(["Do not import this legacy sheet"])
    sheet = workbook.create_sheet("公衆・観光トイレ")
    sheet.append(["公衆トイレ・観光トイレ一覧"])
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def test_normalize_current_sheet_only() -> None:
    raw = workbook_bytes([ROW, [None] * len(ROW)])
    result = parse_workbook(raw, retrieved_at=NOW)
    assert len(result.facilities) == 1
    record = result.facilities[0]
    assert record.id == "kyoto-toilet:A-1"
    assert record.source_record_id == "Ａ－１"
    assert record.address == "下京区検証町"
    assert record.equipment.baby_support is True
    assert record.equipment.ostomate is False
    assert record.equipment.wheelchair is None
    assert record.opening_hours_text == ROW[7]
    assert result.source.retrieved_at == NOW
    assert len(result.original_sha256) == 64


def test_unknown_markers_and_missing_coordinates_remain_unknown() -> None:
    row = ROW.copy()
    row[5:7] = [None, None]
    row[8:11] = ["不明", "", "△"]
    result = parse_workbook(workbook_bytes([row]), retrieved_at=NOW)
    assert result.facilities[0].coordinates is None
    assert result.facilities[0].equipment.model_dump() == {
        "baby_support": None,
        "ostomate": None,
        "wheelchair": None,
    }


@pytest.mark.parametrize(
    "index,value",
    [(0, None), (2, None), (5, None), (6, 91), (5, "invalid"), (5, True), (6, False)],
)
def test_bad_records_fail_instead_of_being_silently_skipped(
    index: int,
    value: object,
) -> None:
    row = ROW.copy()
    row[index] = value
    with pytest.raises((ValueError, ValidationError)):
        parse_workbook(workbook_bytes([row]), retrieved_at=NOW)


def test_duplicate_ids_and_schema_drift_are_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        parse_workbook(workbook_bytes([ROW, ROW]), retrieved_at=NOW)
    with pytest.raises(ValueError, match="columns"):
        parse_workbook(
            workbook_bytes([ROW], headers=["renamed", *HEADERS[1:]]), retrieved_at=NOW
        )
    with pytest.raises(ValueError, match="no facilities"):
        parse_workbook(workbook_bytes([]), retrieved_at=NOW)


def test_packaged_snapshot_preserves_verified_source_coverage() -> None:
    snapshot = load_snapshot()
    assert len(snapshot.facilities) == 136
    assert len({record.id for record in snapshot.facilities}) == 136
    assert all(record.coordinates is not None for record in snapshot.facilities)
    assert snapshot.original_sha256 == (
        "f1b6518b529bf179886dea2eb2d1e2bf0a0ed143d5bd23c72554d00200b57b63"
    )


@pytest.mark.parametrize("retrieved", [None, "2026-12-22T00:00:00+00:00"])
def test_import_cli_preserves_retrieval_semantics_and_existing_output(
    tmp_path: Path,
    retrieved: str | None,
) -> None:
    workbook = tmp_path / "input.xlsx"
    output = tmp_path / "snapshot.json"
    workbook.write_bytes(workbook_bytes([ROW]))
    script = Path(__file__).resolve().parents[1] / "scripts/import_kyoto_toilets.py"
    command = [
        sys.executable,
        str(script),
        str(workbook),
        str(output),
        "--updated-on",
        "2026-09-04",
    ]
    if retrieved is not None:
        command.extend(["--retrieved-at", retrieved])
    subprocess.run(command, check=True, capture_output=True, cwd=tmp_path)
    snapshot = load_snapshot(output)
    assert snapshot.source.retrieved_at == (
        datetime.fromisoformat(retrieved) if retrieved else None
    )
    previous = output.read_bytes()
    workbook.write_bytes(workbook_bytes([ROW, ROW]))
    result = subprocess.run(command, capture_output=True, cwd=tmp_path)
    assert result.returncode != 0
    assert output.read_bytes() == previous


def test_naive_retrieval_timestamp_is_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_workbook(workbook_bytes([ROW]), retrieved_at=datetime(2026, 12, 22))
