"""The history of a place, with invented records."""

import json
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kyoshift.adapters import history_sources as hs
from kyoshift.adapters.place_files import load_blocks, load_places
from kyoshift.adapters.place_sources import Layer
from kyoshift.adapters.tables import TableError
from kyoshift.api.app import create_app
from kyoshift.domain.heian import BlockSnapshot, HeianBlock, heian_address
from kyoshift.domain.models import Coordinates, FacilitySnapshot, SourceMetadata
from kyoshift.domain.places import Category, Place, PlaceSnapshot
from kyoshift.settings import Settings


def layer(*records: dict[str, Any], **more: Any) -> bytes:
    return json.dumps({"features": list(records), **more}).encode()


def dig(number: int = 1, **fields: Any) -> dict[str, Any]:
    empty = dict.fromkeys(("内容", "書名", "公開PDF_", "条坊", "年月日", "正規化"), " ")
    return {
        "geometry": {"type": "Point", "coordinates": [135.75, 35.0]},
        "properties": {"id": number, "西暦年": 1984, **empty, **fields},
    }


def test_excavations_keep_the_words_of_the_source() -> None:
    record = dig(内容="朱雀大路の\x0b側溝を検出。", 条坊="平安宮", 年月日="昭和59年")
    [place] = hs.parse_excavations([layer(record), layer(ONE)])
    assert place.id == "ritsumeikan-heian-excavations:1"
    assert (place.name, place.address, place.url) == ("平安宮", None, None)
    assert place.description == "朱雀大路の 側溝を検出。"
    assert place.history and place.history.surveyed_year == 1984
    assert place.history.surveyed_text == "昭和59年"
    assert place.history.reference is None


def test_an_excavation_without_a_text() -> None:
    [place] = hs.parse_excavations([layer(dig(内容=None)), layer(ONE)])
    assert place.description is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", None),
        ("短い記録", "短い記録"),
        ("あ" * 83, "あ" * 83),
        ("あ" * 84, "あ" * 84 + "…"),
        ("あ" * 80 + "(1591)\x0b\x0b\x0b\x0b\x0b\x0b", "あ" * 80 + "(1591)…"),
        ("あ" * 90 + "。", "あ" * 90 + "。"),
    ],
)
def test_texts_cut_off_by_the_source_are_marked(
    text: str, expected: str | None
) -> None:
    assert hs.finding(text) == expected


@pytest.mark.parametrize(
    ("text", "year", "expected"),
    [
        ("昭和59年（1984）6・4", 1984, 1984),
        ("昭和60（1985）1・18", 1985, 1985),
        ("平成23年(2011)2・20", 2011, 2011),
        ("昭和61年（1864）6・4", 1864, None),
        ("明治45年（1912）7・1", 1912, 1912),
        ("大正元年（1912）8・1", 1912, 1912),
        ("大正2年（1913）8・1", 1913, 1913),
        ("平成3年（2001）9・17", 2001, None),
        ("", 1984, 1984),
    ],
)
def test_a_year_the_source_contradicts_is_unknown(
    text: str, year: int, expected: int | None
) -> None:
    record = dig(年月日=text, 西暦年=year)
    [place] = hs.parse_excavations([layer(record), layer(ONE)])
    assert place.history and place.history.surveyed_year == expected


def test_presenters_are_not_asked_for() -> None:
    [source] = [one for one in hs.HISTORY_SOURCES if one.id == hs.EXCAVATIONS]
    fields = [one.fields for one in source.files if isinstance(one, Layer)]
    assert not any("発表者" in names for names in fields)
    record = dig(発表者="ある個人", 書名="ある報告書")
    [place] = hs.parse_excavations([layer(record), layer(ONE)])
    assert place.history and place.history.reference == "ある報告書"
    assert "ある個人" not in place.model_dump_json()


@pytest.mark.parametrize(
    "raw",
    [
        b'{"error": {"code": 400}}',
        layer(dig(), exceededTransferLimit=True),
        layer(dig(), properties={"exceededTransferLimit": True}),
    ],
)
def test_partial_map_layers_are_refused(raw: bytes) -> None:
    with pytest.raises(TableError):
        hs.parse_excavations([raw, layer(ONE)])


def square(name: str, west: float = 135.75, **shape: Any) -> dict[str, Any]:
    """About 91 m wide and 111 m high."""
    east = west + 0.001
    ring = [[west, 35], [west, 35.001], [east, 35.001], [east, 35], [west, 35]]
    geometry = {"type": "Polygon", "coordinates": [ring], **shape}
    return {"geometry": geometry, "properties": {"Name": name}}


ONE = square("左京一条一坊一町")
TWO = square("左京一条一坊八町", 135.7514)


@pytest.mark.parametrize(
    ("name", "latitude", "located"),
    [
        ("平安京左京一条一坊一町", 35.0031, True),  # 289 m from the center
        ("平安京左京一条一坊一町", 35.0033, False),  # 311 m
        ("平安京左京一条", 35.0033, True),  # Names no single block.
        (" ", 35.0033, True),
    ],
)
def test_positions_far_from_the_reported_block_are_dropped(
    name: str, latitude: float, located: bool
) -> None:
    record = dig(条坊=name)
    record["geometry"]["coordinates"] = [135.7505, latitude]
    [place] = hs.parse_excavations([layer(record), layer(ONE)])
    assert (place.coordinates is not None) == located


def test_blocks_become_open_rings() -> None:
    blocks = hs.parse_blocks([layer(ONE, TWO)])
    assert [len(block.corners) for block in blocks] == [4, 4]


@pytest.mark.parametrize(
    "records",
    [
        [ONE, ONE],
        [square("c_4_32")],
        [square("左京一条一坊一町", type="MultiPolygon")],
        [square("左京一条一坊一町", coordinates=[[], []])],
    ],
)
def test_unexpected_blocks_are_refused(records: list[dict[str, Any]]) -> None:
    with pytest.raises(TableError):
        hs.parse_blocks([layer(*records)])


def metadata(name: str) -> SourceMetadata:
    return SourceMetadata(id=name, title="t", publisher="p", url="u", attribution="a")


BLOCKS = BlockSnapshot(
    source=metadata("blocks"),
    original_sha256=["0" * 64],
    blocks=hs.parse_blocks([layer(ONE, TWO)]),
)


@pytest.mark.parametrize(
    ("latitude", "longitude", "status", "name"),
    [
        (35.0005, 135.7505, "inside", "左京一条一坊一町"),
        (35.0005, 135.7519, "inside", "左京一条一坊八町"),
        (35.0005, 135.7511, "nearest", "左京一条一坊一町"),
        (35.0005, 135.7513, "nearest", "左京一条一坊八町"),
        (35.0014, 135.7505, "nearest", "左京一条一坊一町"),  # 44.5 m north
        (35.00141, 135.7505, "none", None),  # 45.6 m north
        (34.0, 135.7505, "none", None),
    ],
)
def test_heian_address(
    latitude: float, longitude: float, status: str, name: str | None
) -> None:
    found = heian_address(BLOCKS, Coordinates(latitude=latitude, longitude=longitude))
    assert (found.status, found.name) == (status, name)
    assert (found.distance_m is None) == (status == "none")
    assert (found.distance_m == 0) == (status == "inside")


def test_historic_places_go_by_the_address_not_the_code() -> None:
    raw = (
        "id,都道府県コード,名称,読み,住所,緯度,経度,分類1,分類2,分類3\n"
        "1,25,瑠璃堂,るりどう,京都府 京都市左京区 八瀬,35.07,135.83,施設,信仰,お堂\n"
        "2,26,別の寺,,滋賀県 大津市,35.0,135.85,施設,信仰,寺院\n"
    )
    [place] = hs.parse_historic_places([raw.encode()])
    assert (place.name, place.address) == ("瑠璃堂", "京都府京都市左京区八瀬")
    assert place.name_reading == "るりどう"
    assert place.history and place.history.kinds == ["お堂"]


HEADINGS = (
    "台帳ID,管理対象ID,名称,棟名,文化財種類,種別1,種別2,時代,重文指定年月日,"
    "国宝指定年月日,所在地,保管施設の名称,所有者名,緯度,経度\n"
)


def heritage(*rows: str) -> list[Place]:
    return hs.parse_heritage([(HEADINGS + "\n".join(rows)).encode("utf-8-sig")])


def test_heritage_without_owners() -> None:
    row = (
        "102,1551,ある神社,権殿,国宝・重要文化財（建造物）,国宝,近世以前／神社,"
        "江戸末期,19010802,19530331,京都府京都市北区,,ある個人,35.06,135.75"
    )
    [place] = heritage(row, row)  # Two searches can find the same record.
    assert place.id == "bunka-cultural-properties:102-1551"
    assert place.url == "https://kunishitei.bunka.go.jp/heritage/detail/102/1551"
    assert (place.category, place.name) == ("heritage", "ある神社 権殿")
    assert place.coordinates and place.history
    assert place.history.national_treasure_on == date(1953, 3, 31)
    assert place.history.designated_on == date(1901, 8, 2)
    assert place.history.period_text == "江戸末期"
    assert place.history.kinds[1:] == ["国宝", "近世以前／神社"]
    assert "ある個人" not in place.model_dump_json()


def work(number: int, latitude: float, keeper: str = "ある博物館") -> str:
    return f"201,{number},名,,類,,,,,,京都市東山区,{keeper},人,{latitude},135.77"


def test_works_far_from_their_keeper_lose_the_position() -> None:
    places = heritage(
        *(work(number, 35.0) for number in range(3)),
        work(3, 35.0089),  # 990 m
        work(4, 35.0091),  # 1012 m
        work(5, 35.0, "別の館"),  # Two works do not tell which one is right.
        work(6, 35.1, "別の館"),
    )
    assert [one.coordinates is not None for one in places] == [True] * 4 + [
        False,
        True,
        True,
    ]
    assert places[4].note == "保管: ある博物館"


def test_a_search_without_rows_is_refused() -> None:
    found = (HEADINGS + work(1, 35.0)).encode()
    with pytest.raises(TableError):
        hs.parse_heritage([found, HEADINGS.encode()])


@pytest.mark.parametrize(
    ("register", "address", "keeper", "position", "category", "located"),
    [
        ("201", "京都市東山区", "ある博物館", "34.99,135.77", "art_treasure", True),
        ("201", "京都市東山区", "ある博物館", "35.72,139.77", "art_treasure", False),
        ("201", "京都市東山区", "ある博物館", "34.73,135.33", "art_treasure", False),
        ("201", "京都市上京区", "国（文化庁）", "35.02,135.75", "art_treasure", False),
        ("302", "", "", "35.04,135.74", "heritage", True),
        ("901", "", "", "35.04,135.74", "heritage", False),
        ("401", "京都市西京区", "", ",", "heritage", False),
    ],
)
def test_heritage_positions_that_mislead_are_dropped(
    register: str,
    address: str,
    keeper: str,
    position: str,
    category: str,
    located: bool,
) -> None:
    [place] = heritage(f"{register},1,名,,類,,,,,,{address},{keeper},人,{position}")
    assert place.category == category
    assert (place.coordinates is not None) == located


def test_heritage_outside_the_city_and_unknown_registers() -> None:
    assert heritage("102,1,名,,類,,,,,,滋賀県大津市,,人,35.0,135.8") == []
    with pytest.raises(KeyError):
        heritage("999,1,名,,類,,,,,,京都市北区,,人,35.0,135.8")


def made(key: str, category: Category, latitude: float) -> Place:
    return Place(
        id=f"made:{key}",
        source_id="made",
        category=category,
        coordinates=Coordinates(latitude=latitude, longitude=135.7505),
    )


@pytest.fixture
def cl(snapshot: FacilitySnapshot) -> TestClient:
    places = PlaceSnapshot(
        source=metadata("made"),
        original_sha256=["0" * 64],
        places=[
            made("far", "excavation", 35.004),
            made("b", "excavation", 35.002),
            made("a", "excavation", 35.001),
            made("stone", "monument", 35.001),
            made("bench", "bench", 35.0005),
        ],
    )
    # Counted, but farther than the others: its source must be named all the same.
    other = made("x", "excavation", 35.0025).model_copy(
        update={"id": "other:x", "source_id": "other"}
    )
    more = PlaceSnapshot(
        source=metadata("other"), original_sha256=["0" * 64], places=[other]
    )
    config = Settings(_env_file=None, rate_limits=False)
    return TestClient(
        create_app(config, snapshot, places=[places, more], blocks=BLOCKS)
    )


def test_one_question_returns_the_history(cl: TestClient) -> None:
    answer = cl.get("/v1/history?lat=35.0005&lon=135.7505&each=1").json()
    assert answer["heian_block"] == {
        "status": "inside",
        "name": "左京一条一坊一町",
        "distance_m": 0,
    }
    assert {one["id"]: one["total"] for one in answer["records"]} == {
        "excavation": 3,
        "historic_place": 0,
        "heritage": 0,
        "art_treasure": 0,
        "monument": 1,
    }
    [nearest] = answer["records"][0]["nearest"]
    assert nearest["id"] == "made:a" and nearest["distance_m"] > 0
    assert [one["id"] for one in answer["sources"]] == ["blocks", "made", "other"]
    assert answer["notices"]


def test_blocks_are_named_even_without_an_answer(cl: TestClient) -> None:
    answer = cl.get("/v1/history?lat=34.9&lon=135.6").json()
    assert answer["heian_block"]["status"] == "none"
    assert [one["id"] for one in answer["sources"]] == ["blocks"]
    entries = cl.get("/v1/sources").json()["data"]
    assert "blocks" in [one["source"]["id"] for one in entries]


@pytest.mark.parametrize(
    "query",
    ["lat=35", "lat=35&lon=135&radius_m=2001", "lat=35&lon=135&radius_m=nan"]
    + ["lat=35&lon=135&each=11", "lat=91&lon=135"],
)
def test_wrong_questions(cl: TestClient, query: str) -> None:
    assert cl.get(f"/v1/history?{query}").status_code == 422


def test_packaged_positions_agree_with_the_reported_blocks() -> None:
    """Reports name the block they dug in; the plan was made by someone else."""
    blocks = load_blocks()
    assert len(blocks) == 1136
    assert blocks.source.license_name and blocks.source.attribution
    names = {block.name for block in blocks.blocks}
    digs = next(one for one in load_places() if one.source.id == hs.EXCAVATIONS)
    named = [
        heian_address(blocks, place.coordinates).name == name
        for place in digs.places
        if (name := (place.name or "").removeprefix("平安京")) in names
        and place.coordinates
    ]
    assert len(named) > 200 and sum(named) / len(named) > 0.5


def test_a_block_needs_an_area() -> None:
    with pytest.raises(ValueError):
        HeianBlock(name="x", corners=[Coordinates(latitude=35, longitude=135)] * 2)
