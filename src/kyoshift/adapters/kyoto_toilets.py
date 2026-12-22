"""Normalize the licensed current Kyoto City worksheet, never the legacy sheet."""

import hashlib
import unicodedata
from datetime import date, datetime
from importlib.resources import files
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from kyoshift.domain.models import (
    Coordinates,
    Equipment,
    Facility,
    FacilitySnapshot,
    SourceMetadata,
)

SHEET = "公衆・観光トイレ"
HEADERS = (
    "施設名",
    "施設名よみがな",
    "公衆トイレマップ番号",
    "行政区",
    "所在地",
    "経度",
    "緯度",
    "開放時間",
    "ベビー対応",
    "オストメイト対応",
    "車いす対応",
)
SOURCE = SourceMetadata(
    id="kyoto-city-toilets",
    title="公衆トイレ一覧",
    publisher="京都市",
    url="https://data.city.kyoto.lg.jp/dataset/00307/",
    license_name="CC BY 4.0",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    updated_on=date(2026, 9, 4),
    attribution="京都市オープンデータ『公衆トイレ一覧』を利用",
    changes="Selected fields normalized from the current worksheet; IDs namespaced "
    "and equipment markers converted to true/false/null. Opening text preserved.",
    notices=[
        "掲載時点の設備情報です。現在の開放状況や利用可否を保証しません。",
        "ベビー対応の記載は、おむつ交換台の存在を保証するものではありません。",
    ],
)


def text(value: object) -> str | None:
    return str(value).strip() if value is not None and str(value).strip() else None


def flag(value: object) -> bool | None:
    marker = text(value)
    if marker in {"○", "〇"}:
        return True
    if marker == "×":
        return False
    return None


def parse_workbook(
    raw: bytes, *, retrieved_at: datetime | None, updated_on: date = date(2026, 9, 4)
) -> FacilitySnapshot:
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        if SHEET not in workbook.sheetnames:
            raise ValueError("Current toilet worksheet is missing")
        rows = workbook[SHEET].iter_rows(values_only=True)
        next(rows, None)
        headers = [
            str(value or "").replace("\n", "").strip() for value in next(rows, ())
        ]
        if any(headers.count(header) != 1 for header in HEADERS):
            raise ValueError("Required toilet columns are missing or duplicated")
        records: list[Facility] = []
        ids: set[str] = set()
        for row in rows:
            if all(value is None for value in row):
                continue
            values = dict(zip(headers, row, strict=True))
            name = text(values["施設名"])
            record_id = text(values["公衆トイレマップ番号"])
            if name is None or record_id is None:
                raise ValueError("A named facility and map ID are required")
            identifier = "kyoto-toilet:" + unicodedata.normalize("NFKC", record_id)
            if identifier in ids:
                raise ValueError("Duplicate normalized toilet map ID")
            ids.add(identifier)
            lat, lon = values["緯度"], values["経度"]
            if (lat is None) != (lon is None):
                raise ValueError("Incomplete facility coordinates")
            coordinates = None
            if lat is not None:
                if isinstance(lat, bool) or isinstance(lon, bool):
                    raise ValueError("Boolean facility coordinates are invalid")
                if not isinstance(lat, (int, float)) or not isinstance(
                    lon, (int, float)
                ):
                    raise ValueError("Facility coordinates must be numeric")
                coordinates = Coordinates(latitude=lat, longitude=lon)
            address = "".join(
                filter(None, [text(values["行政区"]), text(values["所在地"])])
            )
            records.append(
                Facility(
                    id=identifier,
                    source_record_id=record_id,
                    name=name,
                    name_reading=text(values["施設名よみがな"]),
                    address=address or None,
                    coordinates=coordinates,
                    opening_hours_text=text(values["開放時間"]),
                    equipment=Equipment(
                        baby_support=flag(values["ベビー対応"]),
                        ostomate=flag(values["オストメイト対応"]),
                        wheelchair=flag(values["車いす対応"]),
                    ),
                )
            )
        if not records:
            raise ValueError("Toilet worksheet has no facilities")
        source = SourceMetadata.model_validate(
            {
                **SOURCE.model_dump(),
                "retrieved_at": retrieved_at,
                "updated_on": updated_on,
            }
        )
        return FacilitySnapshot(
            source=source,
            original_sha256=hashlib.sha256(raw).hexdigest(),
            facilities=sorted(records, key=lambda item: item.id),
        )
    finally:
        workbook.close()


def load_snapshot(path: Path | None = None) -> FacilitySnapshot:
    raw = (
        path.read_text(encoding="utf-8")
        if path is not None
        else files("kyoshift")
        .joinpath("data/kyoto-toilets.json")
        .read_text(encoding="utf-8")
    )
    return FacilitySnapshot.model_validate_json(raw)
