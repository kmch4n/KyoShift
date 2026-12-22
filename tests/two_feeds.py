"""A synthetic bus and subway for journeys that change between them."""

from pathlib import Path

from gtfs_files import store

HEAD = "trip_id,stop_id,stop_sequence,arrival_time,departure_time\n"
STOPS = (
    "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,platform_code\n"
)
CALENDAR = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\nwk,1,1,1,1,1,1,1,20261201,20270331\n"
)
STATION, LUGGAGE, TEMPLE = (
    "kyoto-city-subway:st",
    "kyoto-city-bus:l",
    "kyoto-city-bus:t",
)


def rows(*trips: tuple[str, str]) -> str:
    """Trips written as ("name", "stop 10:00 stop 10:05")."""
    text = HEAD
    for name, plan in trips:
        words = plan.split()
        for n, (stop, time) in enumerate(zip(words[::2], words[1::2], strict=True)):
            text += f"{name},{stop},{n},{time}:00,{time}:00\n"
    return text


BUS = (
    ("t1", "l 10:20 t 10:40"),
    ("t2", "l 11:00 t 11:20"),
    ("t3", "l 11:30 t 11:50"),
    ("night", "l 24:10 t 24:30"),
    ("dawn", "l 05:30 t 05:50"),
)
SUBWAY = (("s1", "s1 10:00 s2 10:10"), ("s2", "s1 10:20 s2 10:30"))


def write_two_feeds(root: Path, valid_to: dict[str, str] | None = None) -> None:
    """A station, a luggage stop 5.6 km north beside the subway, then a temple."""
    route = "route_id,route_short_name,route_type\nr,{},{}\n"
    common = {"calendar": CALENDAR, "calendar_dates": None, "transfers": None}
    head = "route_id,service_id,trip_id,trip_headsign\n"
    store(
        root,
        "kyoto-city-bus",
        (valid_to or {}).get("kyoto-city-bus", "20270331"),
        stops=STOPS + "l,荷物前,35.05,135.75,,,A\nt,試験寺,35.10,135.75,,,\n",
        routes=route.format("試験206", 3),
        trips=head + "".join(f"r,wk,{name},試験寺\n" for name, _ in BUS),
        stop_times=rows(*BUS),
        **common,
    )
    store(
        root,
        "kyoto-city-subway",
        (valid_to or {}).get("kyoto-city-subway", "20270331"),
        stops=STOPS
        + "st,試験中央,35.0,135.75,1,,\ns1,試験中央,35.0,135.75,,st,1\n"
        + "sn,試験北,35.0505,135.75,1,,\ns2,試験北,35.0505,135.75,,sn,2\n",
        routes=route.format("試験線", 1),
        trips=head + "".join(f"r,wk,{name},\n" for name, _ in SUBWAY),
        stop_times=rows(*SUBWAY),
        **common,
    )
