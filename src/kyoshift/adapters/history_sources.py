"""Published records of what was at a place before, and how they are read."""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import median
from typing import Any

from kyoshift.adapters.place_sources import (
    CC_BY,
    CHANGES,
    HeritageSearch,
    Layer,
    LinkedFile,
    Origin,
    PlaceSource,
    day,
    point,
    web,
    without_repeats,
)
from kyoshift.adapters.tables import TableError, clean, read_table
from kyoshift.domain.geo import straight_line_m
from kyoshift.domain.heian import HeianBlock
from kyoshift.domain.models import Coordinates, SourceMetadata
from kyoshift.domain.places import Category, History, Place

ARC = "https://services3.arcgis.com/PI6kZkOcyJG3voe2/arcgis/rest/services"
ARC_ITEM = "https://www.arcgis.com/home/item.html?id="


def layer_records(raw: bytes) -> list[dict[str, Any]]:
    """A server sends only a part when there are more records than its limit."""
    answer = json.loads(raw)
    if "features" not in answer:
        raise TableError("the map layer sent no records")
    limits = (answer, answer.get("properties") or {})
    if any(one.get("exceededTransferLimit") for one in limits):
        raise TableError("the map layer sent only a part of its records")
    records: list[dict[str, Any]] = answer["features"]
    return records


# Blocks of the Heian capital ----------------------------------------------------

BLOCK_LAYER = Layer(f"{ARC}/heiankyu_plan_202110/FeatureServer", 4, ("Name",))
BLOCK_NAME = (
    r"[左右]京(北辺|[一二三四五六七八九]条)[一二三四]坊[一二三四五六七八九十]+町"
)


def parse_blocks(raw: Sequence[bytes]) -> list[HeianBlock]:
    blocks = []
    for record in layer_records(raw[0]):
        name = clean(record["properties"]["Name"])
        shape = record["geometry"]
        if (
            not re.fullmatch(BLOCK_NAME, name)
            or shape["type"] != "Polygon"
            or len(shape["coordinates"]) != 1
        ):
            raise TableError("a block of the capital has an unexpected shape or name")
        ring = shape["coordinates"][0][:-1]  # The last point repeats the first.
        blocks.append(
            HeianBlock(
                name=name,
                corners=[
                    Coordinates(latitude=round(lat, 7), longitude=round(lon, 7))
                    for lon, lat in ring
                ],
            )
        )
    if len({block.name for block in blocks}) != len(blocks):
        raise TableError("two blocks of the capital have the same name")
    return blocks


# Excavations --------------------------------------------------------------------

EXCAVATIONS = "ritsumeikan-heian-excavations"
FAR_M = 300  # A block is about 120 m wide.
CUT_AT = 252  # Texts end at 254 bytes, and most letters take three.
ERAS = {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988}


def finding(text: str) -> str | None:
    """Mark a text that the source cut off in the middle of a sentence."""
    words = clean(text)
    if len(text.encode()) >= CUT_AT and not words.endswith("。"):
        return f"{words}…"
    return words or None


def agreed_year(year: int, text: str) -> int | None:
    """The year, unless the Japanese year beside it says another one."""
    stated = re.match(r"(明治|大正|昭和|平成)(\d+)年?[（(]", text)
    if stated and ERAS[stated[1]] + int(stated[2]) != year:
        return None
    return year


def contradicted(
    name: str, found: Coordinates, blocks: Mapping[str, HeianBlock]
) -> bool:
    """Whether the record names a block that is far from its own position."""
    block = blocks.get(name.removeprefix("平安京"))
    if block is None:
        return False
    count = len(block.corners)
    latitude = sum(corner.latitude for corner in block.corners) / count
    longitude = sum(corner.longitude for corner in block.corners) / count
    away = straight_line_m(found.latitude, found.longitude, latitude, longitude)
    return away > FAR_M


def parse_excavations(raw: Sequence[bytes]) -> list[Place]:
    """The second file has the blocks, which show some positions to be wrong."""
    blocks = {block.name: block for block in parse_blocks(raw[1:])}
    places = []
    for record in layer_records(raw[0]):
        fields = record["properties"]
        text = {
            name: clean(fields[name])
            for name in ("書名", "公開PDF_", "条坊", "年月日", "正規化")
        }
        longitude, latitude = record["geometry"]["coordinates"]
        where = point(str(latitude), str(longitude))
        if where and contradicted(text["条坊"], where, blocks):
            where = None
        places.append(
            Place(
                id=f"{EXCAVATIONS}:{fields['id']}",
                source_id=EXCAVATIONS,
                category="excavation",
                name=text["条坊"] or None,
                address=text["正規化"] or None,
                coordinates=where,
                description=finding(fields["内容"] or ""),
                url=web(text["公開PDF_"]),
                history=History(
                    surveyed_text=text["年月日"] or None,
                    surveyed_year=agreed_year(fields["西暦年"], text["年月日"]),
                    reference=text["書名"] or None,
                ),
            )
        )
    return places


# Historical places --------------------------------------------------------------

HISTORIC_PLACES = "codh-historic-places"
CODH_PAGE = "https://geoshape.ex.nii.ac.jp/nrct-poi/"


def parse_historic_places(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(raw[0], ("id", "名称", "読み", "住所", "緯度", "経度", "分類3"))
    return [
        Place(
            id=f"{HISTORIC_PLACES}:{row['id']}",
            source_id=HISTORIC_PLACES,
            category="historic_place",
            name=row["名称"],
            name_reading=row["読み"] or None,
            address=row["住所"].replace(" ", ""),
            coordinates=point(row["緯度"], row["経度"]),
            history=History(kinds=[row["分類3"]] if row["分類3"] else []),
        )
        for row in rows
        # The code column still counts some places under the next prefecture.
        if row["住所"].startswith("京都府")
    ]


# National cultural properties ---------------------------------------------------

HERITAGE = "bunka-cultural-properties"
HERITAGE_SITE = "https://kunishitei.bunka.go.jp"
WARDS = "北 上京 左京 中京 東山 山科 下京 南 右京 西京 伏見".split()
WORLD_HERITAGE = "901"
REGISTERS: Mapping[str, Category] = {
    "101": "heritage",  # Registered buildings
    "102": "heritage",  # National Treasures and Important Cultural Properties
    "302": "heritage",  # Festivals and dances
    "401": "heritage",  # Historic sites, places of scenic beauty, natural monuments
    WORLD_HERITAGE: "heritage",
    "201": "art_treasure",
    "301": "art_treasure",  # Objects of folk culture
}
# Kyoto City with a margin.
CITY_LATITUDES = (34.87, 35.33)
CITY_LONGITUDES = (135.55, 135.89)
STRAY_M = 1000  # Buildings of one university are up to 500 m apart.


def compact_day(text: str) -> date | None:
    """`18970101` as a date; an empty value stays unknown."""
    return day(f"{text[:4]}-{text[4:6]}-{text[6:]}")


def in_city(found: Coordinates | None) -> Coordinates | None:
    if (
        found
        and CITY_LATITUDES[0] <= found.latitude <= CITY_LATITUDES[1]
        and CITY_LONGITUDES[0] <= found.longitude <= CITY_LONGITUDES[1]
    ):
        return found
    return None


def without_strays(places: list[Place]) -> list[Place]:
    """Drop a position far from the other works that the same institution keeps."""
    kept: dict[str, list[Coordinates]] = {}
    for place in places:
        if place.note and place.coordinates:
            kept.setdefault(place.note, []).append(place.coordinates)
    usual = {
        note: (
            median(one.latitude for one in found),
            median(one.longitude for one in found),
        )
        for note, found in kept.items()
        if len(found) >= 3
    }

    def stray(place: Place) -> bool:
        where = place.coordinates
        if where is None or place.note not in usual:
            return False
        middle = usual[place.note]
        return straight_line_m(where.latitude, where.longitude, *middle) > STRAY_M

    return [
        place.model_copy(update={"coordinates": None}) if stray(place) else place
        for place in places
    ]


def parse_heritage(raw: Sequence[bytes]) -> list[Place]:
    places = []
    for part in raw:
        rows = read_table(
            part,
            ("台帳ID", "管理対象ID", "名称", "棟名", "文化財種類", "種別1", "種別2")
            + ("時代", "重文指定年月日", "国宝指定年月日", "所在地", "保管施設の名称")
            + ("緯度", "経度"),
        )
        if not rows:
            raise TableError("a search for cultural properties found nothing")
        for row in rows:
            address, keeper = row["所在地"], row["保管施設の名称"]
            if address and "京都市" not in address:
                continue  # The search also finds words in other columns.
            register = row["台帳ID"]
            # The Agency's own works carry the address of its office, and World
            # Heritage has one point for 17 sites.
            misleading = "文化庁" in keeper or register == WORLD_HERITAGE
            key = f"{register}-{row['管理対象ID']}"
            kinds = (row["文化財種類"], row["種別1"], row["種別2"])
            places.append(
                Place(
                    id=f"{HERITAGE}:{key}",
                    source_id=HERITAGE,
                    category=REGISTERS[register],
                    name=" ".join(filter(None, (row["名称"], row["棟名"]))),
                    address=address or None,
                    coordinates=None
                    if misleading
                    else in_city(point(row["緯度"], row["経度"])),
                    note=f"保管: {keeper}" if keeper else None,
                    url=f"{HERITAGE_SITE}/heritage/detail/{key.replace('-', '/')}",
                    history=History(
                        kinds=list(dict.fromkeys(filter(None, kinds))),
                        period_text=row["時代"] or None,
                        designated_on=compact_day(row["重文指定年月日"]),
                        national_treasure_on=compact_day(row["国宝指定年月日"]),
                    ),
                )
            )
    return without_strays(without_repeats(places))


# Definitions --------------------------------------------------------------------

SHARE_ALIKE = "CC BY-SA（バージョンの記載なし）"
ARC_PUBLISHER = "立命館大学アート・リサーチセンター"


@dataclass(frozen=True)
class BlockSource:
    metadata: SourceMetadata
    files: tuple[Origin, ...]
    parse: Callable[[Sequence[bytes]], list[HeianBlock]]

    @property
    def id(self) -> str:
        return self.metadata.id


HEIAN_BLOCKS = BlockSource(
    SourceMetadata(
        id="ritsumeikan-heian-blocks",
        title="平安京区画ポリゴン 2021-10",
        publisher=ARC_PUBLISHER,
        url=f"{ARC_ITEM}118e4cb515a141febbb2caf41937b472",
        license_name=SHARE_ALIKE,
        license_url=f"{ARC_ITEM}118e4cb515a141febbb2caf41937b472",
        attribution="長宗繁一氏（京都アスニー）作成、立命館大学アート・リサーチセンター公開",
        changes=CHANGES,
        notices=[
            "平安京の区画は復元図による目安です。地図の誤差があり、境界の近くでは"
            "隣の区画の場合があります。",
            "宮殿と役所があった区域（平安宮）は区画データに含まれません。"
            "「none」は、近くに区画のデータが無いという意味です。",
        ],
    ),
    (BLOCK_LAYER,),
    parse_blocks,
)

HISTORY_SOURCES: tuple[PlaceSource, ...] = (
    PlaceSource(
        SourceMetadata(
            id=EXCAVATIONS,
            title="平安京跡データベース 発掘ポイント",
            publisher=ARC_PUBLISHER,
            url=f"{ARC_ITEM}f92be313e482416cad9d55f66429e74b",
            license_name=SHARE_ALIKE,
            license_url=f"{ARC_ITEM}f92be313e482416cad9d55f66429e74b",
            attribution="永田信一氏「平安京発掘史」をもとに"
            "立命館大学アート・リサーチセンターが作成",
            changes=CHANGES,
            notices=[
                "発掘地点は住所から求めた位置で、数百メートルずれている場合があります。",
                "記録にある平安京の区画から300メートルを超えて離れた位置は、"
                "誤りとみなして省いています。",
                "「…」で終わる説明は、元データで文が途中までになっています。",
            ],
        ),
        (
            Layer(
                f"{ARC}/平安京跡データベース_発掘ポイント_20211124/FeatureServer",
                0,
                (
                    "id",
                    "内容",
                    "書名",
                    "公開PDF_",
                    "条坊",
                    "年月日",
                    "西暦年",
                    "正規化",
                ),
            ),
            BLOCK_LAYER,
        ),
        parse_excavations,
    ),
    PlaceSource(
        SourceMetadata(
            id=HISTORIC_PLACES,
            title="『日本歴史地名大系』施設・地点項目データセット",
            publisher="人文学オープンデータ共同利用センター（CODH）",
            url=CODH_PAGE,
            license_name=CC_BY[0],
            license_url=CC_BY[1],
            attribution="『日本歴史地名大系』施設・地点項目データセット（CODH作成）"
            " doi:10.20676/00000456",
            changes=CHANGES,
            notices=["位置は推定を含みます。今は残っていない寺社や屋敷もあります。"],
        ),
        (LinkedFile(CODH_PAGE, r"dataset/nrct-poi-(\d{8})\.csv"),),
        parse_historic_places,
    ),
    PlaceSource(
        SourceMetadata(
            id=HERITAGE,
            title="国指定文化財等データベース",
            publisher="文化庁",
            url=f"{HERITAGE_SITE}/bsys/index",
            license_name="出典を記載すれば自由に利用可（文字情報）",
            license_url=f"{HERITAGE_SITE}/top/policy",
            attribution="国指定文化財等データベース（文化庁）を加工して作成",
            changes=CHANGES,
            notices=[
                "美術工芸品は、保管場所にあっても常に展示されているとは限りません。",
                "美術工芸品の位置は、実際の保管場所と異なる場合があります。",
                "建造物には、住宅や非公開の建物が含まれます。",
            ],
        ),
        tuple(HeritageSearch(f"京都市{ward}区") for ward in WARDS),
        parse_heritage,
    ),
)
