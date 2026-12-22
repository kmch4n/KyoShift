"""Feed reading and every rejection rule in the transit data spec."""

import zipfile
from datetime import date
from pathlib import Path

import pytest
from gtfs_files import FILES, edited, write_feed

from kyoshift.adapters import gtfs
from kyoshift.adapters.gtfs import FeedError, read_feed


def rejected(path: Path) -> FeedError:
    with pytest.raises(FeedError) as caught:
        read_feed(path, "test")
    return caught.value


def test_valid_feed(tmp_path: Path) -> None:
    feed = read_feed(write_feed(tmp_path / "feed.zip"), "test")
    assert (feed.id, feed.version) == ("test", "v1")
    assert (feed.valid_from, feed.valid_to) == (date(2026, 12, 1), date(2027, 3, 31))
    assert set(feed.stops) == {"a", "b", "s", "s1", "s2"}
    assert feed.stops["s"].is_station
    assert feed.stops["s1"].parent_station == "s"
    assert feed.stops["a"].platform == "A"
    assert feed.routes["r"].name == "試験1"

    first = feed.trips["t1"]
    assert (first.headsign, first.service_id) == ("試験橋", "wk")
    assert [(c.stop_id, c.arrival, c.departure) for c in first.calls] == [
        ("a", 36000, 36000),
        ("b", 36300, 36360),
        ("s1", 36600, 36600),
    ]
    assert [(c.can_board, c.can_alight) for c in first.calls] == [
        (True, False),
        (True, True),
        (False, True),
    ]
    night = feed.trips["t2"].calls
    assert night[1].arrival == 25 * 3600 + 600
    assert not night[1].can_board and not night[1].can_alight

    assert feed.services["wk"].weekdays == (True,) * 5 + (False,) * 2
    assert feed.services["wk"].removed == {date(2027, 1, 1)}
    assert feed.services["hol"].added == {date(2027, 1, 1)}


def test_station_rules_expand_and_platform_rules_win(tmp_path: Path) -> None:
    feed = read_feed(write_feed(tmp_path / "feed.zip"), "test")
    assert feed.minimum_changes == {("s1", "b"): 120, ("s2", "b"): 300}
    assert feed.forbidden_changes == {("b", "s1"), ("b", "s2")}


def test_bom_crlf_and_extra_columns_are_accepted(tmp_path: Path) -> None:
    changes = {
        name.removesuffix(".txt"): "\ufeff"
        + "".join(
            f"{line},{'extra' if index == 0 else '余分'}\r\n"
            for index, line in enumerate(text.splitlines())
        )
        for name, text in FILES.items()
    }
    plain = read_feed(write_feed(tmp_path / "plain.zip"), "test")
    assert read_feed(write_feed(tmp_path / "feed.zip", **changes), "test") == plain


@pytest.mark.parametrize("kept", ["calendar", "calendar_dates"])
def test_one_calendar_file_is_enough(tmp_path: Path, kept: str) -> None:
    dropped = "calendar_dates" if kept == "calendar" else "calendar"
    service = "wk" if kept == "calendar" else "hol"
    path = write_feed(
        tmp_path / "feed.zip",
        **{
            dropped: None,
            "trips": f"route_id,service_id,trip_id\nr,{service},t1\nr,{service},t2\n",
        },
    )
    assert service in read_feed(path, "test").services


def test_optional_files_may_be_absent_or_empty(tmp_path: Path) -> None:
    empty = "trip_id,start_time,end_time,headway_secs\n"
    path = write_feed(tmp_path / "feed.zip", transfers=None, frequencies=empty)
    assert read_feed(path, "test").minimum_changes == {}


def test_blank_time_between_stops_is_skipped_and_counted(tmp_path: Path) -> None:
    change = edited("stop_times", "t1,b,2,10:05:00,10:06:00", "t1,b,2,,")
    feed = read_feed(write_feed(tmp_path / "feed.zip", **change), "test")
    assert [call.stop_id for call in feed.trips["t1"].calls] == ["a", "s1"]
    assert feed.untimed_calls == 1


def test_every_blank_time_is_counted(tmp_path: Path) -> None:
    blank = FILES["stop_times.txt"].replace("t1,s1,3", "t1,b,3,,,,\nt1,s1,4")
    blank = blank.replace("t1,b,2,10:05:00,10:06:00", "t1,b,2,,")
    feed = read_feed(write_feed(tmp_path / "feed.zip", stop_times=blank), "test")
    assert feed.untimed_calls == 2


def test_stop_order_follows_sequence_not_file_order(tmp_path: Path) -> None:
    lines = FILES["stop_times.txt"].splitlines(keepends=True)
    shuffled = "".join([lines[0], *reversed(lines[1:])])
    feed = read_feed(write_feed(tmp_path / "feed.zip", stop_times=shuffled), "test")
    assert [call.stop_id for call in feed.trips["t1"].calls] == ["a", "b", "s1"]


@pytest.mark.parametrize(
    "name", ["feed_info", "stops", "routes", "trips", "stop_times"]
)
def test_missing_required_file(tmp_path: Path, name: str) -> None:
    error = rejected(write_feed(tmp_path / "feed.zip", **{name: None}))
    assert (error.file, error.reason) == (f"{name}.txt", "file is missing")


def test_both_calendar_files_missing(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip", calendar=None, calendar_dates=None)
    assert "calendar_dates.txt" in rejected(path).reason


@pytest.mark.parametrize(
    ("name", "old", "new", "row", "reason"),
    [
        ("stops", "stop_lat", "latitude", None, "column stop_lat is missing"),
        ("stops", "platform_code", "stop_name", None, "duplicate columns"),
        ("stops", "b,試験橋", "a,試験橋", 3, "stop_id is duplicated"),
        ("stops", "35.01", "nan", 3, "stop_lat is invalid"),
        ("stops", "35.01", "3_5.01", 3, "stop_lat is invalid"),
        ("stops", "35.01", "33.9", 3, "outside the service area"),
        ("stops", "35.01,135.75", "35.01,137.1", 3, "outside the service area"),
        ("stops", "35.02,135.75,1,,", "35.02,135.75,1,s,", 4, "a station cannot"),
        ("stops", "35.01", "36.01", 3, "outside the service area"),
        ("stops", "35.01,135.75", "35.01,134.9", 3, "outside the service area"),
        ("stops", "35.01", "", 3, "stop_lat is blank"),
        ("stops", "35.01", "north", 3, "stop_lat is invalid"),
        ("stops", "0,s,1", "0,x,1", 5, "parent_station is not usable"),
        ("stops", "0,s,1", "0,a,1", 5, "parent_station is not usable"),
        ("routes", "r,試験1,,3", "r,試験1,,3\nr,試験2,,3", 3, "route_id is duplicated"),
        ("routes", "試験1", "", 2, "route_long_name is blank"),
        ("calendar", "wk,1", "wk,2", 2, "monday is invalid"),
        ("calendar", "20270331", "20270230", 2, "end_date is invalid"),
        ("calendar", "20261201", "20270401", 2, "ends before it starts"),
        ("calendar_dates", "20270101,2", "20270101,3", 2, "exception_type is invalid"),
        ("calendar_dates", "hol", "wk", 3, "exception is duplicated"),
        ("trips", "r,wk", "x,wk", 2, "route_id is unknown"),
        ("trips", "r,wk", "r,x", 2, "service_id is unknown"),
        ("trips", "t2", "t1", 3, "trip_id is duplicated"),
        ("stop_times", "t1,b", "x,b", 3, "trip_id is unknown"),
        ("stop_times", "t1,b", "t1,x", 3, "not a platform"),
        ("stop_times", "t1,b", "t1,s", 3, "not a platform"),
        ("stop_times", "t1,b,2", "t1,b,1", 3, "stop_sequence is duplicated"),
        ("stop_times", "10:05:00", "10:60:00", 3, "arrival_time is invalid"),
        ("stop_times", "10:05:00", "１０:05:00", 3, "arrival_time is invalid"),
        ("stop_times", "t1,b,2", "t1,b,1_0", 3, "stop_sequence is invalid"),
        ("stop_times", "t1,b,2", "t1,b,-1", 3, "stop_sequence is invalid"),
        ("stop_times", "10:10:00,10:10:00", "10:05:30,10:10:00", 4, "time decreases"),
        ("stop_times", "10:05:00", "10:07:00", 3, "departure is before arrival"),
        ("stop_times", "10:05:00", "09:59:00", 3, "time decreases"),
        ("stop_times", "10:00:00,10:00:00", ",", 2, "first or last time is blank"),
        ("stop_times", "10:10:00,10:10:00", ",", 4, "first or last time is blank"),
        ("stop_times", "0,1\n", "9,1\n", 2, "pickup_type is invalid"),
        ("stop_times", "t1,b,2,", "t1,b,2,,", 3, "wrong number of values"),
        ("transfers", "a,b,0", "a,x,0", 5, "transfer stop is unknown"),
        ("transfers", "s,b,2,300", "s,b,2,", 2, "min_transfer_time is blank"),
        ("transfers", "s,b,2,300", "s,b,2,-1", 2, "min_transfer_time is invalid"),
        ("transfers", "s,b,2,300", "s,b,2,86401", 2, "is over a day"),
        ("transfers", "a,b,0", "s1,b,0", 5, "transfer is duplicated"),
        ("feed_info", "20270331", "", 2, "feed_end_date is blank"),
        ("feed_info", "20270331", "20261130", 2, "ends before it starts"),
    ],
)
def test_defect_is_located(
    tmp_path: Path, name: str, old: str, new: str, row: int | None, reason: str
) -> None:
    error = rejected(write_feed(tmp_path / "feed.zip", **edited(name, old, new)))
    assert (error.file, error.row) == (f"{name}.txt", row)
    assert reason in error.reason


def test_unsupported_features_are_rejected(tmp_path: Path) -> None:
    frequencies = "trip_id,start_time,end_time,headway_secs\nt1,10:00:00,11:00:00,600\n"
    path = write_feed(tmp_path / "feed.zip", frequencies=frequencies)
    assert "not supported" in rejected(path).reason
    transfers = "from_stop_id,to_stop_id,transfer_type,from_route_id\na,b,3,r\n"
    path = write_feed(tmp_path / "feed.zip", transfers=transfers)
    assert "not supported" in rejected(path).reason


def test_staying_on_board_is_not_a_change_rule(tmp_path: Path) -> None:
    transfers = "from_stop_id,to_stop_id,transfer_type,from_trip_id\n,,5,t1\n,,4,t1\n"
    feed = read_feed(write_feed(tmp_path / "feed.zip", transfers=transfers), "test")
    assert (feed.minimum_changes, feed.forbidden_changes) == ({}, frozenset())


@pytest.mark.parametrize("rows", [0, 2])
def test_feed_info_needs_exactly_one_row(tmp_path: Path, rows: int) -> None:
    header, row = FILES["feed_info.txt"].splitlines(keepends=True)
    path = write_feed(tmp_path / "feed.zip", feed_info=header + row * rows)
    assert "exactly one row" in rejected(path).reason


@pytest.mark.parametrize("kept", [0, 1])
def test_feed_without_a_usable_trip(tmp_path: Path, kept: int) -> None:
    lines = FILES["stop_times.txt"].splitlines(keepends=True)[: kept + 1]
    path = write_feed(tmp_path / "feed.zip", stop_times="".join(lines))
    assert rejected(path).reason == "no trip can be ridden"


def test_archive_that_is_not_a_zip(tmp_path: Path) -> None:
    path = tmp_path / "feed.zip"
    assert rejected(path).file == "archive"
    path.write_text("Invalid acl:consumerKey.")
    assert "unreadable" in rejected(path).reason


def test_broken_encoding(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip", routes=None)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("routes.txt", FILES["routes.txt"].encode("cp932"))
    error = rejected(path)
    assert (error.file, error.reason) == (
        "routes.txt",
        "unreadable (UnicodeDecodeError)",
    )


def test_damaged_member(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip")
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("stop_times.txt")
    data = bytearray(path.read_bytes())
    start = info.header_offset + 30 + len(info.filename)
    data[start + 5 : start + 25] = b"\xff" * 20
    path.write_bytes(data)
    assert rejected(path).file == "stop_times.txt"


def test_archive_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_feed(tmp_path / "feed.zip")
    monkeypatch.setattr(gtfs, "MAX_MEMBERS", len(FILES) - 1)
    assert rejected(path).reason == "too many members"
    monkeypatch.undo()
    monkeypatch.setattr(gtfs, "MAX_MEMBER_BYTES", 100)
    assert "over the limit" in rejected(path).reason
    monkeypatch.undo()
    monkeypatch.setattr(gtfs, "MAX_TOTAL_BYTES", 500)
    assert "over the limit" in rejected(path).reason


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_other_compression_is_refused(tmp_path: Path, method: int) -> None:
    path = write_feed(tmp_path / "feed.zip")
    with zipfile.ZipFile(path, "a", method) as archive:
        archive.writestr("extra.txt", "x")
    assert rejected(path).reason == "unsupported compression method"


def test_member_larger_than_declared_is_refused(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip", routes=None)
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("routes.txt", FILES["routes.txt"] + "\n" * 1_000_000)
    size, data = len(FILES["routes.txt"].encode()) + 1_000_000, path.read_bytes()
    assert data.count(size.to_bytes(4, "little")) == 2
    path.write_bytes(
        data.replace(size.to_bytes(4, "little"), (60).to_bytes(4, "little"))
    )
    assert rejected(path).file == "routes.txt"


def test_archive_needing_a_newer_zip_version(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip")
    data = bytearray(path.read_bytes())
    data[data.index(b"PK\x01\x02") + 6] = 99
    path.write_bytes(data)
    assert rejected(path).file == "archive"


def test_member_name_that_is_not_utf8(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip")
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("余分.txt", "x")
    path.write_bytes(path.read_bytes().replace("余".encode(), b"\xff\xff\xff"))
    assert rejected(path).reason == "unreadable (UnicodeDecodeError)"


def test_unknown_members_are_never_opened_or_extracted(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "in" / "feed.zip")
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("../escape.txt", "x")
        archive.writestr("stops.txt.bak", b"\xff\xfe")
    read_feed(path, "test")
    assert sorted(p.name for p in tmp_path.rglob("*")) == ["feed.zip", "in"]


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_duplicate_member_names(tmp_path: Path) -> None:
    path = write_feed(tmp_path / "feed.zip")
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("stops.txt", "stop_id\n")
    assert rejected(path).reason == "duplicate member names"
