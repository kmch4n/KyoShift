"""Holidays and the signs of the seasons: read the publishers' files, load ours."""

import csv
import io
import re
import zipfile
from datetime import date, datetime
from functools import cache
from importlib.resources import files

from kyoshift.adapters.tables import TableError
from kyoshift.domain.hours import Holidays
from kyoshift.domain.models import SourceMetadata
from kyoshift.domain.seasons import SeasonRecord, SeasonSign, SeasonSnapshot

FOLDER = files("kyoshift").joinpath("data")
OPEN_DATA = (
    "公共データ利用規約（第1.0版）",
    "https://www.digital.go.jp/resources/open_data/public_data_license_v1.0",
)

HOLIDAYS_URL = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"
HOLIDAYS = SourceMetadata(
    id="cabinet-office-holidays",
    title="国民の祝日",
    publisher="内閣府",
    url="https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html",
    license_name=OPEN_DATA[0],
    license_url=OPEN_DATA[1],
    attribution="内閣府「国民の祝日について」を加工して作成",
    changes="日付だけを抜き出しています。",
)

SEASONS_URL = "https://www.data.jma.go.jp/sakura/data/ruinenchi/ruinenchi_all.zip"
SEASONS = SourceMetadata(
    id="jma-seasons",
    title="生物季節観測の情報（京都）",
    publisher="気象庁",
    url="https://www.data.jma.go.jp/sakura/data/download_ruinenchi.html",
    license_name=OPEN_DATA[0],
    license_url=OPEN_DATA[1],
    attribution="気象庁の生物季節観測累年値を加工して作成",
    changes="京都の値を抜き出し、種目ごとにまとめています。",
    notices=[
        "決まった木や場所での観測で、京都市内すべてに当てはまるものではありません。",
        "過去の記録です。今年の予想ではありません。",
        "動物と多くの植物の観測は2020年で終わっています。",
    ],
)
KYOTO = "759"
OBSERVED = ("8", "9")  # Other marks are for doubtful or missing values.
RECENT = 10


def parse_holidays(raw: bytes) -> frozenset[date]:
    rows = list(csv.reader(io.StringIO(raw.decode("cp932"))))
    if not rows or not rows[0] or "月日" not in rows[0][0]:
        raise TableError("the heading of the holidays changed")
    return frozenset(
        datetime.strptime(row[0], "%Y/%m/%d").date() for row in rows[1:] if row
    )


def _day(text: str) -> str:
    if not re.fullmatch(r"\d{3,4}", text):
        raise TableError("a day of the season records cannot be read")
    found = f"{text[:-2]:0>2}-{text[-2:]}"
    date.fromisoformat(f"2024-{found}")
    return found


def parse_sign(key: str, raw: bytes) -> SeasonSign | None:
    """One sign at every station, or None when Kyoto has no normal day for it."""
    rows = list(csv.reader(io.StringIO(raw.decode("cp932"))))
    row = next((row for row in rows[2:] if row and row[0] == KYOTO), None)
    if row is None:
        return None
    head = rows[1]
    if row[1].strip() != "京都" or len(row) != len(head):
        raise TableError(f"the season table {key} changed")
    values = dict(zip(head, row, strict=True))
    if values["平年値"] == "0":
        return None
    records = [
        SeasonRecord(year=int(head[i]), day=_day(row[i]))
        for i in range(2, len(head) - 1)
        if head[i].isdecimal() and row[i + 1] in OBSERVED
    ]
    return SeasonSign(
        id=key,
        name=rows[0][1],
        normal=_day(values["平年値"]),
        earliest=SeasonRecord(year=int(values["最早年"]), day=_day(values["最早値"])),
        latest=SeasonRecord(year=int(values["最晩年"]), day=_day(values["最晩値"])),
        years=len(records),
        last_year=records[-1].year,
        records=records[-RECENT:],
    )


def parse_seasons(raw: bytes) -> list[SeasonSign]:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        tables = {
            found[1]: archive.read(name)
            for name in archive.namelist()
            if (found := re.search(r"(?:^|/)(\d{3})\.csv$", name))
        }
    signs = [parse_sign(key, table) for key, table in sorted(tables.items())]
    return sorted(filter(None, signs), key=lambda sign: (sign.normal, sign.id))


@cache
def load_holidays() -> Holidays:
    return Holidays.model_validate_json(FOLDER.joinpath("holidays.json").read_bytes())


@cache
def load_seasons() -> SeasonSnapshot:
    return SeasonSnapshot.model_validate_json(
        FOLDER.joinpath("seasons.json").read_bytes()
    )
