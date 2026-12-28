"""What the description page says. Limits and defaults come from the schema itself."""

from dataclasses import dataclass

POSITION = {
    "lat": "緯度（WGS84）。lon と一緒に指定します。",
    "lon": "経度（WGS84）。",
}
PAGING = {
    "limit": "1回に返す件数。",
    "offset": "先頭から飛ばす件数。total と組み合わせて次のページを取得します。",
}
OPEN_AT = (
    "京都の日時（例 2026-12-29T17:00）。公開されている時間の文からみて、"
    "そのとき入れる場所だけを返します。"
)


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    title: str
    text: str
    parameters: dict[str, str]
    answer: tuple[tuple[str, str], ...]
    examples: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    endpoints: tuple[Endpoint, ...]


SECTIONS = (
    Section(
        "spot",
        "ある地点について調べる",
        (
            Endpoint(
                "GET",
                "/v1/around",
                "周辺をまとめて見る",
                "周辺の場所を種類ごとに数え、近いものを添えて返します。"
                "シェアサイクル、停留所、天気も同時に返します。",
                {
                    **POSITION,
                    "radius_m": "探す半径（メートル）。",
                    "each": "種類ごとに載せる件数。",
                },
                (
                    ("places", "種類ごとの total と、近い順の nearest"),
                    ("bicycles", "シェアサイクルのポートと、事業者ごとの状態"),
                    ("stops", "市バスの停留所と地下鉄の駅"),
                    ("weather", "京都府南部の天気予報"),
                ),
                (("清水寺の周辺", "/v1/around?lat=34.9949&lon=135.7850"),),
            ),
            Endpoint(
                "GET",
                "/v1/history",
                "土地の歴史を見る",
                "平安京のどの区画にあたるかと、周辺の発掘記録、歴史的な場所、"
                "国の文化財、石碑を返します。",
                {
                    **POSITION,
                    "radius_m": "探す半径（メートル）。",
                    "each": "種類ごとに載せる件数。",
                },
                (
                    ("heian_block", "平安京での区画。京の外なら、その旨を返します"),
                    ("records", "種類ごとの total と、近い順の nearest"),
                ),
                (("四条烏丸", "/v1/history?lat=35.0037&lon=135.7597"),),
            ),
        ),
    ),
    Section(
        "places",
        "場所を探す",
        (
            Endpoint(
                "GET",
                "/v1/places",
                "条件で探す",
                "種類、設備、名称、位置、日時で絞り込みます。位置を指定すると近い順、"
                "指定しないと ID 順です。",
                {
                    "category": "場所の種類。複数指定すると、どれかに当てはまるもの。",
                    "feature": "設備。複数指定すると、すべて備えているもの。",
                    "source": "出典の ID。/v1/sources で確認できます。",
                    "q": "名称、読み、英語名、住所に含まれる文字。",
                    **POSITION,
                    "radius_m": "探す半径（メートル）。省略すると1000。",
                    "open_at": OPEN_AT,
                    **PAGING,
                },
                (
                    ("data", "場所の記録"),
                    ("total", "条件に合う全件数"),
                    ("opening", "open_at を指定したときの、開・閉・不明の件数"),
                ),
                (
                    (
                        "京都駅周辺の授乳室",
                        "/v1/places?category=baby_care&feature=nursing_room"
                        "&lat=34.9858&lon=135.7588",
                    ),
                    (
                        "12月29日17時に入れる観光地",
                        "/v1/places?category=sight&open_at=2026-12-29T17:00",
                    ),
                ),
            ),
            Endpoint(
                "GET",
                "/v1/places/{identifier}",
                "1件を詳しく見る",
                "1つの場所と、名称と位置から結びつけた別の記録を返します。",
                {"identifier": "場所の ID。"},
                (
                    ("data", "場所の記録"),
                    (
                        "related",
                        "結びついた記録。relation は same_place（同じ場所）、"
                        "part（境内の建物など）、facility（トイレや AED など）、"
                        "belongs_to（自分が属する場所）",
                    ),
                ),
                (("二条城", "/v1/places/kyoto-pref-sights:0000003459"),),
            ),
            Endpoint(
                "GET",
                "/v1/along",
                "道沿いを探す",
                "点を結んだ線の近くにある場所を、歩く順に返します。"
                "線は直線で、道や川は考慮しません。全長は10kmまでです。",
                {
                    "point": "緯度,経度。通る順に2点から20点まで繰り返します。",
                    "within_m": "線からの距離（メートル）。",
                    "category": "場所の種類。複数指定できます。",
                    "feature": "設備。複数指定すると、すべて備えているもの。",
                    "open_at": OPEN_AT,
                    **PAGING,
                },
                (
                    ("data", "場所の記録。along_m は出発点から線に沿った距離"),
                    ("categories", "種類ごとの全件数"),
                    ("length_m", "線の全長"),
                ),
                (
                    (
                        "清水寺から八坂神社までのトイレとベンチ",
                        "/v1/along?point=34.9949,135.7850&point=35.0037,135.7786"
                        "&category=toilet&category=bench",
                    ),
                ),
            ),
            Endpoint(
                "GET",
                "/v1/categories",
                "種類の一覧",
                "場所の種類と、出典ごとの収録件数を返します。",
                {},
                (("data", "種類の id、日本語名、件数"),),
                (("一覧", "/v1/categories"),),
            ),
        ),
    ),
    Section(
        "now",
        "今と季節を知る",
        (
            Endpoint(
                "GET",
                "/v1/bicycles",
                "シェアサイクル",
                "周辺のポートと、借りられる台数、返せる台数を返します。"
                "15分より古い台数は返しません。",
                {
                    **POSITION,
                    "radius_m": "探す半径（メートル）。",
                    "limit": "返す件数。",
                },
                (
                    ("data", "ポートと台数"),
                    ("operators", "事業者ごとの状態（current、stale、unavailable）"),
                ),
                (("京都駅", "/v1/bicycles?lat=34.9858&lon=135.7588"),),
            ),
            Endpoint(
                "GET",
                "/v1/weather",
                "天気",
                "京都府南部の天気予報を返します。",
                {},
                (("status", "current、stale、unavailable のどれか"),),
                (("予報", "/v1/weather"),),
            ),
            Endpoint(
                "GET",
                "/v1/seasons",
                "季節の便り",
                "桜の開花、かえでの紅葉、ほたるの初見など、京都で観測された31種目の"
                "平年日と記録を返します。今年の予想ではありません。",
                {
                    "on": "日付（例 2027-04-01）。"
                    "平年日がこの日に近い種目を、近い順に返します。",
                    "within_days": "on の前後何日までを近いとみなすか。省略すると15。",
                },
                (
                    ("normal", "平年日（月-日）"),
                    ("earliest / latest", "最も早い記録と、最も遅い記録"),
                    ("last_year", "最後に観測した年。2020年で終わった種目があります"),
                    ("days_from_normal", "平年日から on までの日数"),
                ),
                (("4月1日ごろ", "/v1/seasons?on=2027-04-01"),),
            ),
        ),
    ),
    Section(
        "transit",
        "移動する",
        (
            Endpoint(
                "GET",
                "/v1/stops",
                "停留所と駅",
                "市バスの停留所と地下鉄の駅を名称で探します。",
                {"q": "名称。「駅」は省略できます。", "limit": "返す件数。"},
                (("data", "停留所の ID、名称、のりば"),),
                (("四条烏丸", "/v1/stops?q=四条烏丸"),),
            ),
            Endpoint(
                "POST",
                "/v1/journeys",
                "移動案",
                "市バスと地下鉄の時刻表から移動案を求めます。途中に最大3か所の"
                "立ち寄りを入れられます。遅延や運休は反映しません。",
                {
                    "origin": "出発地。stop_group_id、place_id、lat と lon のどれか。",
                    "destination": "目的地。指定のしかたは origin と同じ。",
                    "visits": "立ち寄り先。3か所まで。place、"
                    "minutes（滞在する1〜240分）、label（50文字までの名前。省略可）。",
                    "time": "depart_after（出発）か arrive_by（到着）の片方。"
                    "時差を付けた日時で書きます。",
                    "pace": "歩く速さ。normal か slow。省略すると normal。",
                    "limit": "返す案の数。1から5まで。省略すると3。",
                },
                (
                    ("options", "移動案。legs に乗車、徒歩、待ち、立ち寄りが並びます"),
                    ("feeds", "使った時刻表の版と有効期間"),
                ),
            ),
        ),
    ),
    Section(
        "sources",
        "出典を確かめる",
        (
            Endpoint(
                "GET",
                "/v1/sources",
                "出典の一覧",
                "すべてのデータの提供者、ライセンス、更新日、制約を返します。"
                "データを表示するときは、attribution の文を添えてください。",
                {},
                (("data", "出典と、時刻表の有効期間"),),
                (("一覧", "/v1/sources"),),
            ),
        ),
    ),
)

JOURNEY_EXAMPLE = """{
    "origin": {"lat": 34.9858, "lon": 135.7588},
    "visits": [{"place": {"place_id": "kyoto-toilet:1"}, "minutes": 10}],
    "destination": {"lat": 35.0394, "lon": 135.7292},
    "time": {"depart_after": "2027-01-15T10:00:00+09:00"}
}"""

PLACE_FIELDS = {
    "id": "場所の ID。出典が ID を付けていない場合は、内容が変わると ID も変わります。",
    "source_id": "出典の ID。",
    "category": "場所の種類。",
    "name": "名称。ベンチなど、名称のない場所は null。",
    "name_reading": "読み。",
    "name_en": "英語名。",
    "address": "住所。",
    "coordinates": "緯度と経度。公開されていなければ null。",
    "hours_text": "開いている時間。公開された文のまま。",
    "closed_text": "休みの日。公開された文のまま。",
    "fee_text": "料金。公開された文のまま。",
    "access_text": "行き方。公開された文のまま。",
    "note": "補足。",
    "description": "説明。",
    "url": "公式ページなど。",
    "features": "設備の有無。載っていない項目は不明です。",
    "recorded_on": "記録された日。",
    "history": "指定や調査の記録。歴史に関する種類だけが持ちます。",
    "schedule": "時間と休みの文を読み取った結果。完全に読めたときだけ入ります。",
}

ERRORS = (
    ("401", "このページと /openapi.json のキーが違います。"),
    ("403", "ほかのサイトのページからの呼び出しです。"),
    ("404", "その場所や停留所はありません。"),
    ("413", "送った本文が16KBを超えています。"),
    ("422", "指定に誤りがあります。detail に理由が入ります。"),
    ("429", "回数の上限を超えました。Retry-After の秒数だけ待ってください。"),
    ("500", "API の不具合です。"),
    ("503", "時刻表が使えないか、移動案の検索が混み合っています。"),
)

NOTICES = (
    "0件は、収録したデータに載っていないという意味です。現地に無いとは限りません。",
    "営業時間は公開された文から判断しています。古い情報や臨時休業があり得ます。",
    "距離はすべて直線距離です。",
    "続けて呼べるのは60回までで、その後は1秒に2回です。"
    "移動案は20回までで、その後は4秒に1回です。",
)
