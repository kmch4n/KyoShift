"""What each published place list contains, and how its rows become places.

Values are copied or left out, never guessed. A heading that changed is an error.
"""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError

from kyoshift.adapters.tables import Row, TableError, cells, clean, heading, read_table
from kyoshift.domain.hours import SHUT, read_schedule
from kyoshift.domain.models import Coordinates, FacilitySnapshot, SourceMetadata
from kyoshift.domain.places import Category, Feature, Place, PlaceSnapshot, folded

CITY_PORTAL = "https://data.city.kyoto.lg.jp"
BODIK = "https://data.bodik.jp/dataset"
CC_BY = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")
CHANGES = "必要な項目を抜き出し、共通の形式に変換しています。"
# Kyoto Prefecture with a margin. A point outside is a mistake in the source.
LATITUDES = (34.6, 35.9)
LONGITUDES = (134.8, 136.1)


@dataclass(frozen=True)
class CityFile:
    """The newest resource of a dataset on the city's portal with such a title."""

    dataset: str
    title: str


@dataclass(frozen=True)
class CatalogFile:
    """The one CSV file of a package in the BODIK catalogue."""

    package: str


@dataclass(frozen=True)
class Query:
    """A question to a public database, sent as a form field."""

    url: str
    field: str
    text: str


@dataclass(frozen=True)
class LinkedFile:
    """The newest file a page links to; the pattern's group is its date."""

    page: str
    pattern: str


@dataclass(frozen=True)
class Layer:
    """Some fields of a map layer that is published under CC BY-SA."""

    service: str
    number: int
    fields: tuple[str, ...]


@dataclass(frozen=True)
class HeritageSearch:
    """The rows for one phrase in the Agency for Cultural Affairs' database."""

    phrase: str


@dataclass(frozen=True)
class FreeFile:
    """A file without a date, on a page that puts it under CC0."""

    page: str
    file: str


Origin = CityFile | CatalogFile | Query | LinkedFile | Layer | HeritageSearch | FreeFile


@dataclass(frozen=True)
class PlaceSource:
    metadata: SourceMetadata
    files: tuple[Origin, ...]
    parse: Callable[[Sequence[bytes]], list[Place]]

    @property
    def id(self) -> str:
        return self.metadata.id


def point(lat: str, lon: str) -> Coordinates | None:
    """The coordinates, or None when they are missing or cannot be right."""
    try:
        found = Coordinates(latitude=float(lat), longitude=float(lon))
    except ValueError, ValidationError:
        return None
    inside = (
        LATITUDES[0] <= found.latitude <= LATITUDES[1]
        and LONGITUDES[0] <= found.longitude <= LONGITUDES[1]
    )
    return found if inside else None


def flags(
    row: Row, columns: Mapping[str, Feature], yes: str, no: str
) -> dict[Feature, bool]:
    """Only the two published marks count; anything else stays unknown."""
    marks = {yes: True, no: False}
    return {
        feature: marks[row[column]]
        for column, feature in columns.items()
        if row.get(column) in marks
    }


def digest(*parts: str | None) -> str:
    return hashlib.sha256("\n".join(part or "" for part in parts).encode()).hexdigest()[
        :12
    ]


def joined(*parts: str | None, by: str = " ") -> str | None:
    return by.join(part for part in parts if part) or None


def clock(text: str) -> str | None:
    """A published time; spreadsheets leak some as fractions of a day."""
    if re.fullmatch(r"\d+\.\d+", text):
        minutes = float(text) % 1 * 1440
        if abs(minutes - round(minutes)) > 0.05:
            return None
        return f"{round(minutes) // 60:02}:{round(minutes) % 60:02}"
    if match := re.fullmatch(r"(1900-01-01 )?(\d\d:\d\d):00", text):
        return f"翌{match[2]}" if match[1] else match[2]
    return text if re.search(r"\d[:：時]|[^\d\W]", text) else None


def opening(start: str, end: str) -> str | None:
    """Both ends as published, or nothing when one of them cannot be read."""
    ends = [clock(text) if text else "" for text in (start, end)]
    if None in ends or not any(ends):
        return None
    return "〜".join(text or "" for text in ends)


def web(url: str) -> str | None:
    return url if re.match(r"https?://\S+$", url) else None


def day(text: str) -> date | None:
    try:
        return date.fromisoformat(text.replace("/", "-")[:10])
    except ValueError:
        return None


def without_repeats(places: list[Place]) -> list[Place]:
    """Drop rows that say exactly the same; any other repeated ID is refused later."""
    return list({place.model_dump_json(): place for place in places}.values())


# Kyoto Prefecture ---------------------------------------------------------------

SIGHTS = "kyoto-pref-sights"


def wheelchair(text: str) -> dict[Feature, bool]:
    """Read only the plain statements; conditions stay in the text."""
    found: dict[Feature, bool] = {}
    if text.startswith("車椅子不可"):
        found["wheelchair"] = False
    elif re.match(r"車椅子可(?![(（])", text):
        found["wheelchair"] = True
    # The first statement is about the place itself; later ones may be elsewhere.
    toilet = re.search(r"車椅子対応トイレ(有り(?![(（])|無し|)", text)
    if toilet and toilet[1]:
        found["wheelchair_toilet"] = toilet[1] == "有り"
    return found


def without_mail(text: str) -> str:
    """Mail addresses can belong to a person and are not needed here."""
    return re.sub(
        r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "（メールアドレス省略）", text, flags=re.A
    )


def parse_sights(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0],
        ("NO", "名称", "名称_カナ", "住所", "緯度", "経度", "利用可能日時特記事項")
        + ("利用可能曜日", "料金(詳細)", "説明", "アクセス方法", "バリアフリー情報")
        + ("URL", "情報更新日"),
    )
    return [
        Place(
            id=f"{SIGHTS}:{row['NO']}",
            source_id=SIGHTS,
            category="sight",
            name=row["名称"],
            name_reading=row["名称_カナ"] or None,
            address=row["住所"] or None,
            coordinates=point(row["緯度"], row["経度"]),
            hours_text=row["利用可能日時特記事項"] or None,
            closed_text=without_mail(row["利用可能曜日"]) or None,
            fee_text=row["料金(詳細)"] or None,
            access_text=row["アクセス方法"] or None,
            note=row["バリアフリー情報"] or None,
            description=without_mail(row["説明"]) or None,
            url=web(row["URL"]),
            features=wheelchair(row["バリアフリー情報"]),
            recorded_on=day(row["情報更新日"]),
        )
        for row in rows
    ]


AEDS = "kyoto-pref-aeds"


def parse_aeds(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0],
        ("全国地方公共団体コード", "ID", "名称", "所在地_連結表記", "緯度", "経度")
        + ("設置位置", "利用可能曜日", "開始時間", "終了時間", "利用可能日時特記事項")
        + ("備考",),
    )

    def key(row: Row) -> str:
        """Some towns number nothing."""
        where = (row["緯度"], row["経度"])
        return row["ID"] or digest(row["名称"], row["設置位置"], *where)

    def hours(row: Row) -> str | None:
        """Without days that can be read, the times would seem to hold every day."""
        days, remark = row["利用可能曜日"], row["利用可能日時特記事項"]
        if re.fullmatch(r"\d+|-", days):
            return remark or None
        return joined(days, opening(row["開始時間"], row["終了時間"]), remark)

    return [
        Place(
            id=f"{AEDS}:{row['全国地方公共団体コード']}-{key(row)}",
            source_id=AEDS,
            category="aed",
            name=row["名称"] or None,
            address=row["所在地_連結表記"] or None,
            coordinates=point(row["緯度"], row["経度"]),
            hours_text=hours(row),
            note=joined(row["設置位置"], row["備考"], by="、"),
        )
        for row in rows
    ]


SHOPS = "kyoto-pref-child-friendly"
SHOP_FEATURES: Mapping[str, Feature] = {
    "授乳スペースの有無": "nursing_room",
    "お客様用トイレの有無": "customer_toilet",
    "オムツ替えスペースの有無": "diaper_changing",
    "お子様イスの有無": "child_seat",
    "キッズスペース": "kids_space",
    "ベビーカー入店": "stroller",
}
# Schools, banks, builders and the like are of no use to a visitor.
VISITOR_SHOPS = (
    "グルメ",
    "遊ぶ/レジャー",
    "食料品",
    "スーパー/コンビニ",
    "ショッピング",
    "美容/健康/エステ>銭湯/スパ",
    "美容/健康/エステ>薬局",
)
OTHER_SHOPS = ("ショッピング>車/バイク",)


def for_visitors(categories: str) -> bool:
    return any(
        one.startswith(VISITOR_SHOPS) and not one.startswith(OTHER_SHOPS)
        for one in heading(categories).split("|")
    )


def parse_shops(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0],
        ("店舗・施設名", "施設カテゴリー一覧", "住所", "住所2", "緯度", "経度")
        + ("営業時間", "定休日", "Permalink", *SHOP_FEATURES),
    )

    def key(row: Row) -> str:
        """The number that ends the page's address; a few have no page."""
        number = re.search(r"/(\d+)/?$", row["Permalink"])
        return number[1] if number else digest(row["店舗・施設名"], row["住所"])

    return without_repeats(
        [
            Place(
                id=f"{SHOPS}:{key(row)}",
                source_id=SHOPS,
                category="shop",
                name=row["店舗・施設名"],
                address=joined(row["住所"], row["住所2"]),
                coordinates=point(row["緯度"], row["経度"]),
                hours_text=row["営業時間"] or None,
                closed_text=row["定休日"] or None,
                note=row["施設カテゴリー一覧"].replace("|", "、") or None,
                url=web(row["Permalink"]),
                features=flags(row, SHOP_FEATURES, "あり", "なし"),
            )
            for row in rows
            if for_visitors(row["施設カテゴリー一覧"])
        ]
    )


# Kyoto City ---------------------------------------------------------------------

TOILETS = "kyoto-city-toilets"
FACILITIES = "kyoto-city-facilities"
FACILITY_FILE = CityFile("00003", r"csv")
FACILITY_CATEGORIES: Mapping[str, Category] = {
    "108": "culture",  # Zoo
    "110": "culture",  # International community house
    "111": "culture",  # Human rights museums
    "126": "culture",  # Lifelong learning, museums
    "129": "culture",  # Craft museum, exhibition hall
    "131": "culture",  # Museums, halls
    "133": "culture",  # Townscape museums
    "128": "park",
    "130": "park",  # Forest facilities; the rest are offices for farmers
    "125": "library",
    "135": "parking",
    "138": "smoking_area",
}


FOREST_PLACES = ("1000000190", "1000000191", "1000000192")
NOT_FOR_VISITORS = (
    "1000000187",  # Training center for conservation technicians
    "1000000195",  # Youth hostel
    "1000001031",  # Wholesale markets
    "1000001032",
    "1000001034",  # Research and industry centers
    "1000001762",
    "1000001763",
    "1000001673",  # Animal shelter
)


def is_for_visitors(row: Row) -> bool:
    number, category = row["ID番号(id)"], row["カテゴリ(cate_id)"]
    if category == "130":
        return number in FOREST_PLACES
    return category in FACILITY_CATEGORIES and number not in NOT_FOR_VISITORS


def facility_rows(raw: bytes) -> list[Row]:
    return read_table(
        raw,
        ("ID番号(id)", "公共施設の名称(name)", "よみがな(kana)", "緯度(lat)")
        + ("経度(lng)", "カテゴリ(cate_id)", "所在地(address)", "HPリンク(url)")
        + ("開館時間(利用時間)(optime)", "休館日(holiday)", "利用料(fee)")
        + ("アクセス(access)", "施設のご案内(利用目的・実施内容等)(note)"),
    )


def parse_facilities(raw: Sequence[bytes]) -> list[Place]:
    return [
        Place(
            id=f"{FACILITIES}:{row['ID番号(id)']}",
            source_id=FACILITIES,
            category=FACILITY_CATEGORIES[row["カテゴリ(cate_id)"]],
            name=row["公共施設の名称(name)"],
            name_reading=row["よみがな(kana)"] or None,
            address=row["所在地(address)"] or None,
            coordinates=point(row["緯度(lat)"], row["経度(lng)"]),
            hours_text=row["開館時間(利用時間)(optime)"] or None,
            closed_text=row["休館日(holiday)"] or None,
            fee_text=row["利用料(fee)"] or None,
            access_text=row["アクセス(access)"] or None,
            description=row["施設のご案内(利用目的・実施内容等)(note)"] or None,
            url=web(row["HPリンク(url)"]),
        )
        for row in facility_rows(raw[0])
        if is_for_visitors(row)
    ]


WATER = "kyoto-city-water-refill"


def parse_water(raw: Sequence[bytes]) -> list[Place]:
    """The list has no coordinates; an equal, unique facility name supplies them."""
    facilities = facility_rows(raw[1])
    names = Counter(folded(row["公共施設の名称(name)"]) for row in facilities)
    known = {
        name: point(row["緯度(lat)"], row["経度(lng)"])
        for row in facilities
        if names[name := folded(row["公共施設の名称(name)"])] == 1
    }
    rows = read_table(raw[0], ("施設名", "施設住所", "設置場所", "給水機の種類"))
    return without_repeats(
        [
            Place(
                id=f"{WATER}:{digest(row['施設名'], row['施設住所'], row['設置場所'])}",
                source_id=WATER,
                category="drinking_water",
                name=row["施設名"],
                address=row["施設住所"] or None,
                coordinates=known.get(folded(row["施設名"])),
                note=joined(row["設置場所"], row["給水機の種類"], by="、"),
            )
            for row in rows
            if row["施設名"]
        ]
    )


BABY_CARE = "kyoto-city-baby-care"
BABY_COLUMNS: Mapping[str, Feature] = {
    "施設設備(おむつ替えスペース)": "diaper_changing",
    "施設設備(授乳スペース(搾乳スペースとしてもご利用いただけます))": "nursing_room",
}


def parse_baby_care(raw: Sequence[bytes]) -> list[Place]:
    notes = [name.replace("施設設備(", "施設設備備考(", 1) for name in BABY_COLUMNS]
    rows = read_table(
        raw[0],
        ("施設名", "場所", "緯度経度_緯度", "緯度経度_経度", *BABY_COLUMNS, *notes),
    )
    places = []
    for row in rows:
        features = flags(row, BABY_COLUMNS, "1", "0")
        if not any(features.values()):
            continue
        texts = dict.fromkeys(row[name] for name in notes)
        places.append(
            Place(
                id=f"{BABY_CARE}:{digest(row['施設名'], row['場所'])}",
                source_id=BABY_CARE,
                category="baby_care",
                name=row["施設名"],
                address=row["場所"] or None,
                coordinates=point(row["緯度経度_緯度"], row["緯度経度_経度"]),
                note=joined(*texts, by="、"),
                features=features,
            )
        )
    return without_repeats(places)


BINS = "kyoto-city-street-bins"
BIN_HEADINGS = ["設置区域", "行政区", "所在地", "緯度", "経度", "種類", "基数"]


def parse_bins(raw: Sequence[bytes]) -> list[Place]:
    """Two heading rows: the last heading covers general and recyclable waste."""
    rows = cells(raw[0])
    if (
        len(rows) < 2
        or [heading(value) for value in rows[0][:7]] != BIN_HEADINGS
        or rows[1][6:8] != ["普通", "資源"]
    ):
        raise TableError("the headings of the street bins changed")
    places = []
    for row in rows[2:]:
        area, ward, address, lat, lon, kind, general, recyclable = row[:8]
        if not address:
            continue
        features: dict[Feature, bool] = {}
        if general.isdecimal():
            features["general_waste"] = int(general) > 0
        if recyclable.isdecimal():
            features["recyclable_waste"] = int(recyclable) > 0
        places.append(
            Place(
                id=f"{BINS}:{digest(ward, address, lat, lon, kind)}",
                source_id=BINS,
                category="waste_bin",
                address=f"{ward}{address}",
                coordinates=point(lat, lon),
                note=joined(area, kind, by="、"),
                features=features,
            )
        )
    return without_repeats(places)


BICYCLE_PARKING = "kyoto-city-bicycle-parking"


def parse_bicycle_parking(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0],
        ("ID", "施設名", "所在地", "料金(詳細説明)", "営業_開始", "営業_終了")
        + ("公営・民営", "緯度", "経度", "閉鎖"),
    )
    return [
        Place(
            id=f"{BICYCLE_PARKING}:{row['ID']}",
            source_id=BICYCLE_PARKING,
            category="bicycle_parking",
            name=row["施設名"],
            address=row["所在地"] or None,
            coordinates=point(row["緯度"], row["経度"]),
            hours_text=opening(row["営業_開始"], row["営業_終了"]),
            fee_text=row["料金(詳細説明)"] or None,
            note=row["公営・民営"] or None,
        )
        for row in rows
        if row["施設名"] and not row["閉鎖"]
    ]


SHELTERS = "kyoto-city-shelters"


def parse_shelters(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0], ("全市No.", "施設名", "最大収容人数", "住所", "北緯", "東経")
    )
    return [
        Place(
            id=f"{SHELTERS}:{row['全市No.']}",
            source_id=SHELTERS,
            category="shelter",
            name=row["施設名"],
            address=row["住所"] or None,
            coordinates=point(row["北緯"], row["東経"]),
            note=f"最大収容人数 {row['最大収容人数']}人"
            if row["最大収容人数"].isdecimal()
            else None,
        )
        for row in rows
        if row["全市No."].isdecimal() and row["施設名"]
    ]


WIFI = "kyoto-city-wifi"


def parse_wifi(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(
        raw[0],
        ("名称", "名称_英語", "所在地_連結表記", "緯度", "経度", "SSID", "提供エリア"),
    )
    return without_repeats(
        [
            Place(
                id=f"{WIFI}:{digest(row['名称'], row['緯度'], row['経度'])}",
                source_id=WIFI,
                category="wifi",
                name=row["名称"] or None,
                name_en=row["名称_英語"] or None,
                address=row["所在地_連結表記"] or None,
                coordinates=point(row["緯度"], row["経度"]),
                note=joined(row["SSID"], row["提供エリア"], by="、"),
            )
            for row in rows
        ]
    )


MONUMENTS = "kyoto-city-monuments"


def degrees(text: str) -> str:
    """`34.59291` means 34°59'29.1"; the last zeros may be missing."""
    match = re.fullmatch(r"(\d+)\.(\d{1,6})", text)
    if match is None:
        return ""
    digits = match[2].ljust(5, "0")
    minutes, seconds = int(digits[:2]), int(digits[2:4]) + float(f"0.{digits[4:]}")
    if minutes >= 60 or seconds >= 60:
        return ""
    return f"{int(match[1]) + minutes / 60 + seconds / 3600:.6f}"


def parse_monuments(raw: Sequence[bytes]) -> list[Place]:
    rows = read_table(raw[0], ("番号", "名称", "住所", "北緯", "東経"))
    return without_repeats(
        [
            Place(
                id=f"{MONUMENTS}:{row['番号']}",
                source_id=MONUMENTS,
                category="monument",
                name=row["名称"],
                address=row["住所"] or None,
                coordinates=point(degrees(row["北緯"]), degrees(row["東経"])),
            )
            for row in rows
            if row["番号"] and row["名称"]
        ]
    )


# OpenStreetMap ------------------------------------------------------------------

OSM = "openstreetmap"
OSM_CATEGORIES: Mapping[tuple[str, str], Category] = {
    ("amenity", "toilets"): "toilet",
    ("amenity", "drinking_water"): "drinking_water",
    ("amenity", "bench"): "bench",
    ("amenity", "shelter"): "rest_shelter",
    ("amenity", "luggage_locker"): "luggage_locker",
    ("tourism", "viewpoint"): "viewpoint",
}
OSM_QUERY = """
[out:json][timeout:60][bbox:34.87,135.62,35.12,135.86];
(
  nwr[amenity~"^(toilets|drinking_water|bench|shelter|luggage_locker)$"];
  nwr[tourism=viewpoint];
);
out tags center;
"""
OSM_FEATURES: Mapping[str, Feature] = {
    "wheelchair": "wheelchair",
    "toilets:wheelchair": "wheelchair_toilet",
    "changing_table": "diaper_changing",
}


def parse_osm(raw: Sequence[bytes]) -> list[Place]:
    answer = json.loads(raw[0])
    if "remark" in answer:  # The server stopped early and sent a part.
        raise TableError("OpenStreetMap sent an incomplete answer")
    places = []
    for element in answer["elements"]:
        tags: Row = {key: clean(value) for key, value in element["tags"].items()}
        category = next(
            (kind for (k, v), kind in OSM_CATEGORIES.items() if tags.get(k) == v), None
        )
        # Bus stop roofs are not places to rest at length, and a toilet for customers
        # would look like one for everybody.
        if (
            category is None
            or tags.get("access") in ("no", "private", "customers", "permit")
            or tags.get("disused") == "yes"
            or re.search("閉鎖|職員", tags.get("name", ""))
            or tags.get("shelter_type") == "public_transport"
        ):
            continue
        where = element.get("center", element)
        key = f"{element['type']}/{element['id']}"
        places.append(
            Place(
                id=f"{OSM}:{key.replace('/', '-')}",
                source_id=OSM,
                category=category,
                name=tags.get("name") or None,
                name_en=tags.get("name:en") or None,
                coordinates=point(str(where.get("lat")), str(where.get("lon"))),
                hours_text=tags.get("opening_hours") or None,
                fee_text=tags.get("charge")
                or {"yes": "有料", "no": "無料"}.get(tags.get("fee", "")),
                url=f"https://www.openstreetmap.org/{key}",
                features=flags(tags, OSM_FEATURES, "yes", "no"),
                recorded_on=day(tags.get("check_date", "")),
            )
        )
    return places


# Kamo River ---------------------------------------------------------------------

CHERRY_TREES = "kamogawa-cherry-trees"
CHERRY_PAGE = "https://sakura.mirko.jp/"


def parse_cherry_trees(raw: Sequence[bytes]) -> list[Place]:
    """Each value is a rank and its name, such as `2_枝垂れタイプ`."""
    rows = read_table(
        raw[0],
        (
            "個体ID",
            "桜のタイプ",
            "木の大きさ",
            "お花見最適度",
            "緯度",
            "経度",
            "撮影日",
        ),
    )

    def label(row: Row, column: str) -> str:
        found = re.fullmatch(r"\d_(.+)", row[column])
        if found is None:
            raise TableError(f"{column} has an unknown value")
        return found[1]

    return [
        Place(
            id=f"{CHERRY_TREES}:{row['個体ID']}",
            source_id=CHERRY_TREES,
            category="cherry_tree",
            coordinates=point(row["緯度"], row["経度"]),
            note=f"{label(row, '桜のタイプ')}、大きさ：{label(row, '木の大きさ')}、"
            f"お花見：{label(row, 'お花見最適度')}",
            recorded_on=day(row["撮影日"]),
        )
        for row in rows
        if row["個体ID"].startswith("skr")  # The second row holds the terms' names.
    ]


def city(id_: str, title: str, dataset: str, *notices: str) -> SourceMetadata:
    return SourceMetadata(
        id=id_,
        title=title,
        publisher="京都市",
        url=f"{CITY_PORTAL}/dataset/{dataset}/",
        license_name=CC_BY[0],
        license_url=CC_BY[1],
        attribution=f"京都市オープンデータ『{title}』を利用",
        changes=CHANGES,
        notices=list(notices),
    )


def prefecture(id_: str, title: str, package: str, *notices: str) -> SourceMetadata:
    return SourceMetadata(
        id=id_,
        title=title,
        publisher="京都府",
        url=f"{BODIK}/{package}",
        license_name=CC_BY[0],
        license_url=CC_BY[1],
        attribution=f"京都府オープンデータ『{title}』を利用",
        changes=CHANGES,
        notices=list(notices),
    )


SOURCES: tuple[PlaceSource, ...] = (
    PlaceSource(
        prefecture(
            SIGHTS,
            "観光施設一覧",
            "260002_kankou_shisetsu",
            "2015〜2021年に更新された情報です。料金や時間は公式サイトで確認してください。",
        ),
        (CatalogFile("260002_kankou_shisetsu"),),
        parse_sights,
    ),
    PlaceSource(
        city(MONUMENTS, "いしぶみリスト", "00018", "位置は2016年の公開データです。"),
        (CityFile("00018", r"csv"),),
        parse_monuments,
    ),
    PlaceSource(
        city(FACILITIES, "京都市等の施設に関する情報（一覧表）", "00003"),
        (FACILITY_FILE,),
        parse_facilities,
    ),
    PlaceSource(
        city(BABY_CARE, "おむつ替えスペース・授乳スペース", "00689"),
        (CityFile("00689", r"xlsx"),),
        parse_baby_care,
    ),
    PlaceSource(
        city(BINS, "街頭ごみ容器一覧", "00693"),
        (CityFile("00693", r"街頭ごみ容器一覧.*xlsx"),),
        parse_bins,
    ),
    PlaceSource(
        city(
            WATER,
            "「給水スポット」（マイボトル用給水機）の設置施設",
            "00637",
            "位置は、同じ名称の京都市施設がある場合だけ補っています。",
        ),
        (CityFile("00637", r"xlsx"), FACILITY_FILE),
        parse_water,
    ),
    PlaceSource(
        city(
            BICYCLE_PARKING,
            "駐輪場情報一覧",
            "00208",
            "2020年6月末時点の情報です。",
        ),
        (CityFile("00208", r"駐輪場データ.*xlsx"),),
        parse_bicycle_parking,
    ),
    PlaceSource(
        city(
            SHELTERS,
            "指定避難所",
            "00030",
            "災害時に開設される避難所は、京都市の発表で確認してください。",
        ),
        (CityFile("00030", r"01指定避難所.*xlsx"),),
        parse_shelters,
    ),
    PlaceSource(
        SourceMetadata(
            **{
                **city(WIFI, "公衆無線LANアクセスポイント一覧", "").model_dump(),
                "url": f"{BODIK}/261009_",
            }
        ),
        (CatalogFile("261009_"),),
        parse_wifi,
    ),
    PlaceSource(
        prefecture(
            AEDS,
            "AED設置箇所一覧",
            "260002_aed",
            "使用できる時間は施設によって異なります。緊急時は119番に通報してください。",
        ),
        (CatalogFile("260002_aed"),),
        parse_aeds,
    ),
    PlaceSource(
        prefecture(SHOPS, "キッズフレンドリー施設一覧", "260002_kidsopendata"),
        (CatalogFile("260002_kidsopendata"),),
        parse_shops,
    ),
    PlaceSource(
        SourceMetadata(
            id=OSM,
            title="OpenStreetMap",
            publisher="OpenStreetMap contributors",
            url="https://www.openstreetmap.org/copyright",
            license_name="ODbL 1.0",
            license_url="https://opendatacommons.org/licenses/odbl/1-0/",
            attribution="© OpenStreetMap contributors",
            changes=CHANGES,
            notices=[
                "誰でも編集できるデータで、載っていない設備もあります。",
                "駅の改札内や店舗など、利用者専用のトイレは含めていません。",
            ],
        ),
        (Query("https://overpass-api.de/api/interpreter", "data", OSM_QUERY),),
        parse_osm,
    ),
    PlaceSource(
        SourceMetadata(
            id=CHERRY_TREES,
            title="京都鴨川の桜マップデータ",
            publisher="林正洋",
            url=CHERRY_PAGE,
            license_name="CC0 1.0",
            license_url="https://creativecommons.org/publicdomain/zero/1.0/",
            attribution="京都鴨川の桜マップ（林正洋）",
            changes=CHANGES,
            notices=[
                "2022年3月に調べた、四条から出町柳までの鴨川沿いの302本です。",
                "お花見に向くかどうかは作成者の評価です。",
            ],
        ),
        (FreeFile(CHERRY_PAGE, "LOD/sakuradata.xlsx"),),
        parse_cherry_trees,
    ),
)


def toilets(snapshot: FacilitySnapshot) -> PlaceSnapshot:
    """The city's toilets as places, under the IDs they have had from the start."""
    places = []
    for facility in snapshot.facilities:
        stated: dict[Feature, bool | None] = {
            "wheelchair_toilet": facility.equipment.wheelchair,
            "ostomate": facility.equipment.ostomate,
            "baby_support": facility.equipment.baby_support,
        }
        places.append(
            Place(
                id=facility.id,
                source_id=snapshot.source.id,
                category="toilet",
                name=facility.name,
                name_reading=facility.name_reading,
                address=facility.address,
                coordinates=facility.coordinates,
                hours_text=facility.opening_hours_text,
                features={k: v for k, v in stated.items() if v is not None},
            )
        )
    return scheduled(
        PlaceSnapshot(
            source=snapshot.source,
            original_sha256=[snapshot.original_sha256],
            places=places,
        )
    )


def scheduled(snapshot: PlaceSnapshot) -> PlaceSnapshot:
    """Add the opening times that can be read completely."""
    if snapshot.source.id == AEDS:  # Days and times are mixed into one text.
        return snapshot
    # These publish no closing days, because they have no field for them.
    stated = snapshot.source.id not in (TOILETS, BICYCLE_PARKING, OSM)
    places = [
        place.model_copy(
            update={
                "schedule": read_schedule(place.hours_text, place.closed_text, stated)
            }
        )
        # Some names end in `（休館中）` while the old texts are still there.
        if place.hours_text and not SHUT.search(place.name or "")
        else place
        for place in snapshot.places
    ]
    return snapshot.model_copy(update={"places": places})
