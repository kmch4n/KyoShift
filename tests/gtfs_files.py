"""A tiny synthetic feed. Nothing in it comes from an operator."""

import hashlib
import json
import zipfile
from pathlib import Path

FILES: dict[str, str] = {
    "feed_info.txt": "feed_start_date,feed_end_date,feed_version\n"
    "20261201,20270331,v1\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,"
    "platform_code\n"
    "a,試験駅前,35.00,135.75,0,,A\n"
    "b,試験橋,35.01,135.75,,,\n"
    "s,試験駅,35.02,135.75,1,,\n"
    "s1,試験駅,35.02,135.75,0,s,1\n"
    "s2,試験駅,35.021,135.75,0,s,2\n"
    "exit,試験駅出口,,,2,s,\n",
    "routes.txt": "route_id,route_short_name,route_long_name,route_type\nr,試験1,,3\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,"
    "sunday,start_date,end_date\n"
    "wk,1,1,1,1,1,0,0,20261201,20270331\n",
    "calendar_dates.txt": "service_id,date,exception_type\n"
    "wk,20270101,2\nhol,20270101,1\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign\n"
    "r,wk,t1,試験橋\nr,hol,t2,\n",
    "stop_times.txt": "trip_id,stop_id,stop_sequence,arrival_time,departure_time,"
    "pickup_type,drop_off_type\n"
    "t1,a,1,10:00:00,10:00:00,0,1\n"
    "t1,b,2,10:05:00,10:06:00,,\n"
    "t1,s1,3,10:10:00,10:10:00,1,0\n"
    "t2,a,1,24:50:00,24:50:00,,\n"
    "t2,b,2,25:10:00,25:10:00,2,3\n",
    "transfers.txt": "from_stop_id,to_stop_id,transfer_type,min_transfer_time\n"
    "s,b,2,300\ns1,b,2,120\nb,s,3,\na,b,0,\n",
}


def write_feed(path: Path, **changes: str | None) -> Path:
    """Write the feed, replacing `name` for name.txt, or dropping it if None."""
    files: dict[str, str | None] = {**FILES}
    files.update({f"{name}.txt": text for name, text in changes.items()})
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            if text is not None:
                archive.writestr(name, text)
    return path


def edited(name: str, old: str, new: str) -> dict[str, str | None]:
    text = FILES[f"{name}.txt"]
    assert text.count(old) == 1, f"{old!r} must appear once in {name}.txt"
    return {name: text.replace(old, new)}


def store(
    root: Path, feed_id: str, valid_to: str = "20270331", **changes: str | None
) -> None:
    """Install a feed the way the update command does."""
    if valid_to != "20270331":
        info = FILES["feed_info.txt"]
        changes["feed_info"] = info.replace("20270331", valid_to)
    archive = write_feed(root / feed_id / "feed.zip", **changes)
    manifest = {
        "feed_id": feed_id,
        "published_on": "2026-12-17",
        "version": "v1",
        "valid_from": "2026-12-01",
        "valid_to": f"{valid_to[:4]}-{valid_to[4:6]}-{valid_to[6:]}",
        "retrieved_at": "2026-12-22T00:00:00Z",
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    }
    (root / feed_id / "manifest.json").write_text(json.dumps(manifest))
