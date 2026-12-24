"""Convert the providers' live answers, and read them back from local files."""

import logging
import os
import stat
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from kyoshift.adapters.place_sources import CC_BY, CHANGES, point, web
from kyoshift.domain.live import (
    BicycleFile,
    Forecast,
    ForecastDay,
    Port,
    RainPeriod,
    WeeklyField,
)
from kyoshift.domain.models import Coordinates, SourceMetadata

logger = logging.getLogger(__name__)

TOKYO = ZoneInfo("Asia/Tokyo")
GBFS = "https://api-public.odpt.org/api/v4/gbfs"
FORECAST_URL = "https://www.jma.go.jp/bosai/forecast/data/forecast/260000.json"
AREA = "260010"  # Southern Kyoto Prefecture
STATION = "61286"  # Kyoto
WEATHER = "jma-forecast"
MOST_UNREADABLE = 0.05
RAIN_PERIOD = timedelta(hours=6)
MAX_FILE_BYTES = 20_000_000

# Our name for each operator, and the name in the feed's address.
OPERATORS: Mapping[str, str] = {
    "docomo-bike-share": "docomo-cycle",
    "hello-cycling": "hellocycling",
}
BICYCLE_NOTICE = (
    "台数は取得時点のもので、到着時に借りられること、返せることを保証しません。"
)
LIVE_SOURCES: Mapping[str, SourceMetadata] = {
    "docomo-bike-share": SourceMetadata(
        id="docomo-bike-share",
        title="ドコモ・バイクシェア ポート情報",
        publisher="株式会社ドコモ・バイクシェア",
        url="https://docomo-cycle.jp/",
        license_name=CC_BY[0],
        license_url=CC_BY[1],
        attribution="株式会社ドコモ・バイクシェア / 公共交通オープンデータセンター",
        changes=CHANGES,
        notices=[BICYCLE_NOTICE],
    ),
    "hello-cycling": SourceMetadata(
        id="hello-cycling",
        title="HELLO CYCLING ポート情報",
        publisher="OpenStreet株式会社",
        url="https://www.hellocycling.jp/",
        license_name=CC_BY[0],
        license_url=CC_BY[1],
        attribution="OpenStreet株式会社 / 公共交通オープンデータセンター",
        changes=CHANGES,
        notices=[BICYCLE_NOTICE],
    ),
    WEATHER: SourceMetadata(
        id=WEATHER,
        title="天気予報（京都府南部）",
        publisher="気象庁",
        url="https://www.jma.go.jp/bosai/forecast/#area_type=offices&area_code=260000",
        license_name="公共データ利用規約（第1.0版）",
        license_url="https://www.digital.go.jp/resources/open_data/public_data_license_v1.0",
        attribution="気象庁ホームページの天気予報を加工して作成",
        changes="京都府南部と京都の値を抜き出し、日ごとにまとめています。",
        notices=["気象庁が発表した予報です。警報や注意報は含みません。"],
    ),
}


def parse_ports(source_id: str, information: Any, status: Any) -> BicycleFile:
    """Join the two GBFS files. Ports outside the area or without a state are left."""
    states = {one["station_id"]: one for one in status["data"]["stations"]}
    ports = []
    unreadable = 0
    for one in information["data"]["stations"]:
        where = point(str(one["lat"]), str(one["lon"]))
        state = states.get(one["station_id"])
        if where is None or state is None or not state["is_installed"]:
            continue
        try:
            ports.append(_port(source_id, one, where, state))
        except KeyError, TypeError, ValueError, OverflowError:
            unreadable += 1
    if unreadable > len(ports) * MOST_UNREADABLE:
        raise ValueError(f"{unreadable} ports cannot be read")
    return BicycleFile(source_id=source_id, ports=ports)


def _port(source_id: str, one: Any, where: Coordinates, state: Any) -> Port:
    capacity = one.get("capacity", one.get("vehicle_capacity"))
    return Port(
        id=f"{source_id}:{one['station_id']}",
        name=one["name"],
        coordinates=where,
        url=web((one.get("rental_uris") or {}).get("web") or ""),
        capacity=int(capacity) if capacity is not None else None,
        observed_at=datetime.fromtimestamp(state["last_reported"], TOKYO),
        renting=state["is_renting"],
        returning=state["is_returning"],
        bicycles=state["num_bikes_available"],
        free_docks=state.get("num_docks_available"),
    )


def parse_forecast(answer: Any) -> Forecast:
    """Bring the agency's near and weekly forecasts together by day."""
    near, week = answer
    days: dict[Any, dict[str, Any]] = {}

    def of(text: str) -> dict[str, Any]:
        return days.setdefault(datetime.fromisoformat(text).date(), {})

    def series(part: Any, number: int, code: str) -> tuple[list[str], Any]:
        table = part["timeSeries"][number]
        area = next(one for one in table["areas"] if one["area"]["code"] == code)
        return table["timeDefines"], area

    times, weather = series(near, 0, AREA)
    for time, kind, text in zip(
        times, weather["weatherCodes"], weather["weathers"], strict=True
    ):
        of(time).update(weather_code=kind, weather_text=" ".join(text.split()))
    area_name = weather["area"]["name"]

    times, rain = series(near, 1, AREA)
    for time, percent in zip(times, rain["pops"], strict=True):
        # The first period starts when the forecast is issued, but ends on schedule.
        start = datetime.fromisoformat(time)
        end = start.replace(hour=start.hour // 6 * 6, minute=0) + RAIN_PERIOD
        if percent:
            of(time).setdefault("rain", []).append(
                RainPeriod(start=start, end=end, percent=int(percent))
            )

    times, near_temperatures = series(near, 2, STATION)
    issued = datetime.fromisoformat(near["reportDatetime"])
    for time, value in zip(times, near_temperatures["temps"], strict=True):
        # Midnight stands for the low and 9:00 for the high. Today's low is over
        # when the forecast is issued, and the agency repeats the high in its place.
        moment = datetime.fromisoformat(time)
        if value and moment.hour == 9:
            of(time)["high_c"] = int(value)
        elif value and moment.hour == 0 and moment.date() > issued.date():
            of(time)["low_c"] = int(value)

    def fill(text: str, field: WeeklyField, value: str | int) -> None:
        """The near forecast wins; what it lacks is marked as weekly."""
        day = of(text)
        if field not in day and not (field == "rain_percent" and "rain" in day):
            day[field] = value
            day.setdefault("from_weekly", []).append(field)

    times, weather = series(week, 0, AREA)
    for time, kind, percent in zip(
        times, weather["weatherCodes"], weather["pops"], strict=True
    ):
        fill(time, "weather_code", kind)
        if percent:
            fill(time, "rain_percent", int(percent))
    times, weekly = series(week, 1, STATION)
    for time, low, high in zip(
        times, weekly["tempsMin"], weekly["tempsMax"], strict=True
    ):
        if low:
            fill(time, "low_c", int(low))
        if high:
            fill(time, "high_c", int(high))

    return Forecast(
        office=near["publishingOffice"],
        area=area_name,
        temperature_station=near_temperatures["area"]["name"],
        issued_at=issued,
        weekly_issued_at=datetime.fromisoformat(week["reportDatetime"]),
        days=[ForecastDay(day=day, **values) for day, values in sorted(days.items())],
    )


def read_regular(path: Path) -> bytes:
    """Read a plain file of a sensible size.

    The writer is the only part that talks to the internet. Whatever it leaves here
    must not make the reader wait or fill its memory.
    """
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise ValueError("not a regular file")
    with open(handle, "rb") as file:
        content = file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("over the size limit")
    return content


class LiveFiles:
    """Read the files that scripts/update_live.py writes, again when they change."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._read: dict[str, tuple[tuple[int, int], BaseModel | None]] = {}

    def bicycles(self) -> dict[str, BicycleFile | None]:
        return {name: self._load(name, BicycleFile) for name in OPERATORS}

    def forecast(self) -> Forecast | None:
        return self._load(WEATHER, Forecast)

    def _load[Kind: BaseModel](self, name: str, kind: type[Kind]) -> Kind | None:
        path = self._folder / f"{name}.json"
        try:
            state = path.stat()
            version = (state.st_mtime_ns, state.st_ino)
            known = self._read.get(name)
            if known is None or known[0] != version:
                known = (version, self._parse(path, kind))
                self._read[name] = known
        except OSError:
            return None
        return known[1] if isinstance(known[1], kind) else None

    @staticmethod
    def _parse[Kind: BaseModel](path: Path, kind: type[Kind]) -> Kind | None:
        try:
            return kind.model_validate_json(read_regular(path))
        except ValueError:
            logger.error("Live file %s cannot be used", path.name)
            return None
