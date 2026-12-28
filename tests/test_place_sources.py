"""Every parser against small invented files, then the packaged snapshots."""

import io
import json
from collections.abc import Sequence

import pytest
from openpyxl import Workbook

from kyoshift.adapters import place_sources as ps
from kyoshift.adapters.place_files import PLACE_SOURCES, load_places
from kyoshift.adapters.tables import TableError, read_table
from kyoshift.domain.places import CATEGORIES, PlaceIndex


def sheet(*rows: Sequence[object]) -> bytes:
    book = Workbook()
    page = book.active
    assert page is not None
    for row in rows:
        page.append(list(row))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def table(*rows: Sequence[str], encoding: str = "utf-8-sig") -> bytes:
    return "\r\n".join(",".join(row) for row in rows).encode(encoding)


def records(head: str, *rows: dict[str, str]) -> bytes:
    names = head.split()
    return table(names, *([row.get(name, "") for name in names] for row in rows))


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp932"])
def test_table_reads_published_encodings(encoding: str) -> None:
    raw = table(["名称", "緯度　"], ["寺　院", "35"], ["", ""], encoding=encoding)
    assert read_table(raw, ["名称", "緯度"]) == [{"名称": "寺 院", "緯度": "35"}]


@pytest.mark.parametrize("head", [["名称"], ["名称", "緯度", "緯度"]])
def test_table_refuses_changed_headings(head: list[str]) -> None:
    with pytest.raises(TableError, match="緯度"):
        read_table(table(head), ["名称", "緯度"])


@pytest.mark.parametrize(
    ("lat", "lon"),
    [("34.59", "135"), ("35.91", "135"), ("35", "134.79"), ("35", "136.11")]
    + [("", ""), ("x", "135"), ("nan", "135"), ("35", "13.5"), ("135.7", "35.0")],
)
def test_impossible_positions_are_unknown(lat: str, lon: str) -> None:
    assert ps.point(lat, lon) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", {}),
        ("車椅子可", {"wheelchair": True}),
        ("車椅子可（要介助）", {}),
        ("車椅子一部可", {}),
        ("車椅子不可", {"wheelchair": False}),
        (
            "車椅子可車椅子対応トイレ無し",
            {"wheelchair": True, "wheelchair_toilet": False},
        ),
        ("車椅子可（要介助）車椅子対応トイレ有り", {"wheelchair_toilet": True}),
        (
            "車椅子対応トイレ無し（近くに車椅子対応トイレ有り）",
            {"wheelchair_toilet": False},
        ),
        ("車椅子対応トイレ有り（ただし、別の建物）", {}),
        ("車椅子対応トイレ有り（別棟）車椅子対応トイレ無し", {}),
    ],
)
def test_wheelchair_conditions_are_not_promises(
    text: str, expected: dict[str, bool]
) -> None:
    assert ps.wheelchair(text) == expected


SIGHT_HEAD = (
    "NO 名称 名称_カナ 住所 緯度 経度 利用可能曜日 利用可能日時特記事項 "
    "料金（詳細） 説明 アクセス方法 バリアフリー情報 URL 情報更新日"
)


def test_sights_keep_the_publishers_words() -> None:
    row = {
        "NO": "0001",
        "名称": "見本寺",
        "緯度": "35.01 ",
        "経度": "135.7",
        "利用可能日時特記事項": "9時～17時",
        "料金（詳細）": "一般 400円",
        "URL": "javascript:alert(1)",
        "情報更新日": "2019-02-13",
    }
    [place] = ps.parse_sights([records(SIGHT_HEAD, row)])
    assert place.id == "kyoto-pref-sights:0001"
    assert (place.hours_text, place.fee_text) == ("9時～17時", "一般 400円")
    assert place.coordinates is not None and place.coordinates.latitude == 35.01
    assert place.url is None and place.name_reading is None
    assert str(place.recorded_on) == "2019-02-13"


AED_HEAD = (
    "全国地方公共団体コード ID 名称 所在地_連結表記 緯度 経度 設置位置 "
    "利用可能曜日 開始時間 終了時間 利用可能日時特記事項 備考"
)


def test_aeds_without_a_number_stay_apart() -> None:
    town = {"全国地方公共団体コード": "262013", "緯度": "35.1", "経度": "135.1"}
    places = ps.parse_aeds(
        [
            records(
                AED_HEAD,
                {**town, "ID": "7", "開始時間": "9:00", "終了時間": "17:00"},
                {**town, "名称": "学校"},
                {**town, "名称": "会館"},
            )
        ]
    )
    assert places[0].id == "kyoto-pref-aeds:262013-7"
    assert places[0].hours_text == "9:00〜17:00"
    assert len({place.id for place in places}) == 3


@pytest.mark.parametrize(
    ("days", "start", "end", "remark", "expected"),
    [
        ("月火", "09:00", "0.708333333", "祝日休み", "月火 09:00〜17:00 祝日休み"),
        ("", "25569.35417", "25569.89583", "", "08:30〜21:30"),
        ("", "9時", "19:00（土17：00）", "", "9時〜19:00（土17：00）"),
        ("月火", "09:00", "0.7077", "", "月火"),
        ("月火", "9", "17:00", "", "月火"),
        ("123456", "09:00", "17:00", "祝日休み", "祝日休み"),
        ("-", "-", "-", "", None),
    ],
)
def test_aed_hours_are_readable_or_missing(
    days: str, start: str, end: str, remark: str, expected: str | None
) -> None:
    row = {
        "利用可能曜日": days,
        "開始時間": start,
        "終了時間": end,
        "利用可能日時特記事項": remark,
        "備考": "2020年3月閉校",
    }
    [place] = ps.parse_aeds([records(AED_HEAD, row)])
    assert place.hours_text == expected
    assert place.note == "2020年3月閉校"


def test_opening_past_midnight() -> None:
    assert ps.opening("04:30:00", "1900-01-01 01:00:00") == "04:30〜翌01:00"


def test_mail_addresses_and_markup_are_removed() -> None:
    row = {"NO": "1", "名称": "店", "利用可能曜日": "予約はa.b@example.comへ<br>どうぞ"}
    [place] = ps.parse_sights([records(SIGHT_HEAD, row)])
    assert place.closed_text == "予約は（メールアドレス省略）へ どうぞ"


SHOP_HEAD = (
    "店舗・施設名 施設カテゴリー一覧 住所 住所２ 緯度 経度 営業時間 定休日 Permalink "
    + " ".join(ps.SHOP_FEATURES)
)


def test_shops_for_visitors_only_and_unknown_equipment() -> None:
    def shop(name: str, category: str, link: str = "https://x.jp/") -> dict[str, str]:
        return {"店舗・施設名": name, "施設カテゴリー一覧": category, "Permalink": link}

    raw = records(
        SHOP_HEAD,
        {
            **shop("茶店", "グルメ>カフェ", "https://x.jp/2015/42"),
            "オムツ替えスペースの有無": "あり",
            "授乳スペースの有無": "なし",
            "お客様用トイレの有無": "不明",
        },
        shop("銀行", "暮らしのサービス>銀行／金融／保険"),
        shop("車店", "ショッピング>車／バイク"),
        shop("両方", "暮らしのサービス|グルメ>和食"),
        shop("同じ住所の別の店", "食料品"),
        shop("両方", "暮らしのサービス|グルメ>和食"),
    )
    places = ps.parse_shops([raw])
    assert [place.name for place in places] == ["茶店", "両方", "同じ住所の別の店"]
    assert places[0].id == "kyoto-pref-child-friendly:42"
    assert places[0].features == {"diaper_changing": True, "nursing_room": False}
    assert len({place.id for place in places}) == 3


FACILITY_HEAD = (
    "ID番号（id) 公共施設の名称(name) よみがな（kana） 緯度(lat) 経度(lng) "
    "カテゴリ(cate_id) 所在地(address) ＨＰリンク(url) 開館時間（利用時間）(optime) "
    "休館日(holiday) 利用料(fee) アクセス(access) "
    "施設のご案内（利用目的・実施内容等）(note)"
)


def facility(number: str, name: str, category: str) -> dict[str, str]:
    return {
        "ID番号（id)": number,
        "公共施設の名称(name)": name,
        "緯度(lat)": f"35.0{number}",
        "経度(lng)": "135.7",
        "カテゴリ(cate_id)": category,
    }


FACILITY_CSV = records(
    FACILITY_HEAD,
    facility("1", "見本美術館", "131"),
    facility("2", "見本保育所", "113"),
    facility("3", "市民 センター", "102"),
    facility("4", "分館", "102"),
    facility("5", "分館", "102"),
    facility("1000001109", "農業委員会事務局", "130"),
    facility("1000001031", "卸売市場", "131"),
)


def test_facilities_for_residents_are_left_out() -> None:
    [place] = ps.parse_facilities([FACILITY_CSV])
    assert (place.name, place.category) == ("見本美術館", "culture")


def test_water_gets_a_position_only_from_one_equal_name() -> None:
    raw = sheet(
        ["区", "施設名", "施設住所", "設置場所", "給水機の種類"],
        ["北区", "市民センター", "A", "1階", "冷水"],
        ["北区", "分館", "B", None, "冷水"],
        ["北区", "市民センター別館", "C", None, "冷水"],
    )
    places = ps.parse_water([raw, FACILITY_CSV])
    assert places[0].coordinates is not None
    assert places[0].coordinates.latitude == 35.03
    assert [place.coordinates for place in places[1:]] == [None, None]


def test_baby_care_needs_at_least_one_facility() -> None:
    head = ["施設名", "場所", "緯度経度_緯度", "緯度経度_経度"]
    for name in (
        "おむつ替えスペース",
        "授乳スペース（搾乳スペースとしてもご利用いただけます）",
    ):
        head += [f"施設設備({name})", f"施設設備備考({name})"]
    raw = sheet(
        head,
        ["駅", "東山区", 35.0, 135.7, 1, "改札内", 0, None],
        ["学校", "北区", 35.0, 135.7, 0, None, 0, None],
    )
    [place] = ps.parse_baby_care([raw])
    assert place.features == {"diaper_changing": True, "nursing_room": False}
    assert place.note == "改札内"


BIN_ROWS = (
    [*ps.BIN_HEADINGS, None],
    [None, None, None, None, None, None, "普通", "資源"],
)


def test_bins_tell_the_two_kinds_of_waste_apart() -> None:
    row = ["区域", "左京区", "某町", 35.0, 135.7, "鉄筒型"]
    [both, general] = ps.parse_bins(
        [sheet(*BIN_ROWS, [*row, 2, 1], [*row[:3], 35.1, 135.7, "籠", 1, None])]
    )
    assert both.features == {"general_waste": True, "recyclable_waste": True}
    assert general.features == {"general_waste": True}
    assert both.name is None and both.address == "左京区某町"
    with pytest.raises(TableError):
        ps.parse_bins([sheet(BIN_ROWS[0], [None] * 6 + ["資源", "普通"])])


def test_closed_bicycle_parking_is_left_out() -> None:
    head = (
        "ID 施設名 公営・民営 所在地 料金（詳細説明） "
        "営業_開始 営業_終了 閉鎖 経度 緯度"
    )
    row = {"施設名": "駐輪場", "経度": "135.7", "緯度": "35.0", "営業_開始": "5:00"}
    raw = records(head, {**row, "ID": "1"}, {**row, "ID": "2", "閉鎖": "2020/3"})
    [place] = ps.parse_bicycle_parking([raw])
    assert place.id.endswith(":1") and place.hours_text == "5:00〜"


def test_shelters_and_wifi() -> None:
    raw = sheet(
        ["全市\nNo.", "施設名", "最大収容人数", "住所", "北緯", "東経"],
        [1, "小学校", 1427, "北区", "35.04289379", "135.75676882"],
        ["計", None, 1427, None, None, None],
    )
    [shelter] = ps.parse_shelters([raw])
    assert shelter.note == "最大収容人数 1427人" and shelter.coordinates is not None
    head = "名称 名称_英語 所在地_連結表記 緯度 経度 SSID 提供エリア"
    row = {"名称": "店", "緯度": "35.0", "経度": "135.7"}
    assert len(ps.parse_wifi([records(head, row, row)])) == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("35.01017", 35 + 1 / 60 + 1.7 / 3600),
        ("135.4539", 135 + 45 / 60 + 39 / 3600),
        ("35.6017", None),
        ("35.0160", None),
        ("35", None),
        ("", None),
    ],
)
def test_monument_degrees(text: str, expected: float | None) -> None:
    found = ps.degrees(text)
    if expected is None:
        assert found == ""
    else:
        assert float(found) == pytest.approx(expected, abs=1e-6)


def test_openstreetmap_leaves_private_and_bus_shelters_out() -> None:
    def node(number: int, **tags: str) -> dict[str, object]:
        return {"type": "node", "id": number, "lat": 35, "lon": 135.7, "tags": tags}

    way = {
        "type": "way",
        "id": 9,
        "center": {"lat": 35, "lon": 135.7},
        "tags": {"amenity": "toilets", "wheelchair": "limited", "changing_table": "no"}
        | {"fee": "yes", "access": "yes"},
    }
    answer = {
        "elements": [
            node(1, amenity="bench"),
            node(2, amenity="toilets", access="private"),
            node(4, amenity="toilets", access="customers"),
            node(5, amenity="toilets", name="閉鎖"),
            node(6, amenity="toilets", disused="yes"),
            node(3, amenity="shelter", shelter_type="public_transport"),
            way,
        ]
    }
    bench, toilet = ps.parse_osm([json.dumps(answer).encode()])
    assert (bench.id, bench.name, bench.features) == ("openstreetmap:node-1", None, {})
    assert toilet.features == {"diaper_changing": False}
    assert toilet.fee_text == "有料"
    with pytest.raises(TableError):
        ps.parse_osm([json.dumps({**answer, "remark": "timed out"}).encode()])


def test_packaged_snapshots_are_complete_and_credited() -> None:
    snapshots = load_places()
    index = PlaceIndex(snapshots)  # Refuses repeated IDs and sources.
    assert {one.source.id for one in snapshots} == {one.id for one in PLACE_SOURCES}
    for snapshot in snapshots:
        source = snapshot.source
        assert source.license_name and source.license_url and source.attribution
        assert source.changes and source.retrieved_at
        located = [place for place in snapshot.places if place.coordinates]
        assert len(located) > len(snapshot.places) * 0.4, source.id
        assert all("/" not in place.id for place in snapshot.places)
    assert all(counts for counts in index.counts().values())
    assert set(index.counts()) == set(CATEGORIES)


CHERRY_HEAD = (
    "個体ID",
    "桜のタイプ",
    "木の大きさ",
    "お花見最適度",
    "緯度",
    "経度",
    "撮影日",
)


def test_cherry_trees() -> None:
    terms = ["rdfs:label"] * len(CHERRY_HEAD)
    tree = ["skr1", "2_枝垂れタイプ", "3_普通", "0_不適", "35.0", "135.7", "2022-03-12"]
    (found,) = ps.parse_cherry_trees([sheet(CHERRY_HEAD, terms, tree)])
    assert (found.id, found.category) == ("kamogawa-cherry-trees:skr1", "cherry_tree")
    assert found.note == "枝垂れタイプ、大きさ：普通、お花見：不適"
    assert str(found.recorded_on) == "2022-03-12"
    tree[1] = "枝垂れ"
    with pytest.raises(TableError):
        ps.parse_cherry_trees([sheet(CHERRY_HEAD, terms, tree)])
