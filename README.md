# KyoShift

京都の観光や街歩きに役立つオープンデータを1つの API に集めるプロジェクトです。観光地、トイレ、休憩場所、シェアサイクルの台数、天気、公共交通の時刻表などを、同じ形式で調べられます。この API を基盤にして Web UI を開発します。

[公共交通オープンデータチャレンジ2026](https://challenge2026.odpt.org/)への出品に向けたプロジェクトです。

## 実現したいこと

公共交通と街の施設の情報を組み合わせます。特に、京都駅でスーツケースを預けてから目的地へ向かう場面を重視しています。

- 荷物の預け先への移動や受付にかかる時間を含めて、移動案を検討する。
- トイレなどの施設に立ち寄った後に乗れる便を探す。
- 観光地の混雑予測に合わせて、訪問時刻や移動案を比較する。

これらは実装候補です。初期の対応範囲は、データの利用条件や精度を確認しながら決めます。

API は複数の利用場面に対応する汎用性を持たせます。上の利用例は API の入出力や検索結果を検証するために使います。将来はモバイルアプリや MCP からの利用も想定しています。

## 現在の状態

公衆トイレの検索、市バス・地下鉄の停留所検索、時刻表に基づく移動案の検索を行う API と、それを使う Web 画面を実装しています。画面では、荷物預けやトイレの寄り道を入れた移動案を調べ、直接行く場合との差を確認できます。<https://kyoshift.kmchan.jp> で公開しています。公開用の設定と手順は [公開の仕様](docs/specs/hosting.md) にまとめています。施設検索には京都市の公開データ136件を使用します。

これに加えて、観光地、授乳室、ごみ箱、給水場所、Wi-Fi、AED など20種類の場所と、シェアサイクルの台数、天気予報を調べられる API を実装しました。公開中のサイトの API でも使えますが、画面にはまだ反映していません。さらに、発掘調査の記録、平安京の区画、歴史的な場所、国の文化財を取り込み、ある地点の歴史をまとめて返す API を加えました。こちらはまだ公開していません。荷物預かりと混雑予測は、データの取得・再利用条件を確認してから追加します。

開発は24時間稼働する Ubuntu Server 上で進めます。通常の自動テストには外部 API や実際の認証情報を使いません。

## セットアップと検証

Python 3.14.4 と [uv](https://docs.astral.sh/uv/getting-started/installation/)、画面の開発には Node.js 22 と [pnpm](https://pnpm.io/ja/installation)、Google Chrome を使用します。CI の uv は `0.9.26` に固定しています。初回のセットアップには Python やパッケージを取得するためのネットワーク接続が必要です。

```bash
uv sync --locked
pnpm --dir web install --frozen-lockfile
uv run --locked --no-env-file python scripts/check.py
```

検証コマンドは、Python 側の Ruff・mypy・pytest と、画面側の Prettier・型チェック・ビルド・ブラウザーテストを同時に実行し、すべて通った場合だけ成功します。ブラウザーテストは、架空の時刻表を読み込んだ API に画面をつないで行います。ファイルの自動修正は行いません。GitHub Actions でも同じコマンドを実行します。

Claude Code で開発する場合は、文書以外に未検証の変更があると、応答の終了時に [Stop フック](scripts/stop_hook.py)が同じ検証を実行し、失敗を最大3回まで作業中のセッションに返します。実データを使う受け入れ確認は `scripts/accept.py` で行います。

個別のテストや自動整形は次のコマンドで実行できます。

```bash
uv run --locked --no-env-file pytest tests/test_health.py
uv run --locked --no-env-file ruff format .
```

## ローカルで API を起動する

```bash
KYOSHIFT_API_DOCS=true uv run --locked --no-env-file uvicorn kyoshift.api.app:create_app --factory --reload --host 127.0.0.1 --port 8092
```

- 動作確認：`http://127.0.0.1:8092/health`。正常時は `{"status": "ok"}` を返します。
- API ドキュメント：`http://127.0.0.1:8092/docs`。
- OpenAPI：`http://127.0.0.1:8092/openapi.json`。

API ドキュメントと OpenAPI は、`KYOSHIFT_API_DOCS=true` を付けて起動したときだけ表示します。他サイトからの呼び出しの拒否、同じ接続元からの回数制限、本文の大きさの制限は常に有効です。詳しくは[公開時の制限](docs/specs/hosting.md#limits)を参照してください。

health check はプロセスの応答確認です。外部データの取得状況や鮮度は確認しません。

## 画面を起動する

画面をビルドしてから API を起動すると、`http://127.0.0.1:8092/` で開けます。

```bash
pnpm --dir web build
uv run --locked uvicorn kyoshift.api.app:create_app --factory --host 127.0.0.1 --port 8092
```

画面に載せる問い合わせ先は `.env` の `KYOSHIFT_CONTACT` に設定します。入力した場所や用事の名前は保存しません。画面を編集しながら確認する場合は、API を起動したまま `pnpm --dir web dev` を実行し、表示された URL を開いてください。

## 利用できる API

| エンドポイント | 内容 |
| --- | --- |
| `GET /v1/sources` | 出典・ライセンス・更新情報・接続状況と制約の一覧 |
| `GET /v1/around` | ある地点の周辺にある場所、シェアサイクル、停留所と、天気をまとめて取得 |
| `GET /v1/history` | ある地点の平安京での区画と、周辺の発掘記録、歴史的な場所、国の文化財、石碑をまとめて取得 |
| `GET /v1/categories` | 場所の種類と収録件数の一覧 |
| `GET /v1/places` | 場所の検索。種類、設備、名称、周辺で絞り込み |
| `GET /v1/bicycles` | 周辺のシェアサイクルのポートと台数。ライブデータの取得が必要 |
| `GET /v1/weather` | 京都府南部の天気予報。ライブデータの取得が必要 |
| `GET /v1/facilities` | 公衆トイレの名称・設備・周辺検索。認証情報は不要 |
| `GET /v1/stops` | 市バスの停留所と地下鉄の駅の名称検索。時刻表データの取得が必要 |
| `POST /v1/journeys` | 最大3か所の立ち寄りを含む移動案の検索。出発時刻か到着時刻を指定。時刻表データの取得が必要 |

```bash
curl --get http://127.0.0.1:8092/v1/around --data 'lat=34.9949' --data 'lon=135.7850'
curl --get http://127.0.0.1:8092/v1/history --data 'lat=35.0037' --data 'lon=135.7597'
curl --get http://127.0.0.1:8092/v1/places --data 'category=baby_care' --data 'feature=nursing_room' --data 'lat=34.9858' --data 'lon=135.7588'
curl --get http://127.0.0.1:8092/v1/facilities --data-urlencode 'q=清水' --data 'wheelchair=true'
curl --get http://127.0.0.1:8092/v1/facilities --data 'lat=34.9858' --data 'lon=135.7588' --data 'radius_m=1000'
```

場所の `features` には、出典に書かれている設備だけが入ります。書かれていない項目は不明という意味です。0件の種類も、現地に無いことを示すものではありません。

施設検索は `limit` と `offset` でページを指定できます。周辺検索の距離は直線距離です。徒歩時間、現在の開放状況、設備の現地での利用可否は保証しません。設備の不明値は `null` のまま返します。「ベビー対応」は、おむつ交換台の有無とは区別しています。

移動案の検索では、出発地・立ち寄り先・目的地に、停留所検索や施設検索で得た ID、または座標を指定します。次の例は、京都駅の近くから出発し、30分の用事を済ませてから金閣寺の近くへ向かう移動案を求めます。

```bash
curl http://127.0.0.1:8092/v1/journeys --json '{"origin": {"lat": 34.9858, "lon": 135.7588}, "visits": [{"place": {"lat": 35.0037, "lon": 135.7597}, "label": "荷物預かり", "minutes": 30}], "destination": {"lat": 35.0394, "lon": 135.7292}, "time": {"depart_after": "2026-12-23T10:00:00+09:00"}}'
```

結果は時刻表どおりに運行した場合の案です。遅延、運休、混雑は反映しません。徒歩の時間は直線距離からの推定で、川や階段、信号は考慮していません。

停留所検索と移動案の検索は、ローカルに取得した市バスと地下鉄の時刻表データを使います。取得していない場合や利用期限を過ぎた場合は HTTP 503 を返し、施設検索はそのまま使えます。取得方法は「データの出典と更新」を参照してください。

入力の不備は HTTP 422 を返します。詳しい入出力と制約は [API 仕様](docs/specs/data-api.md) とローカルの `/docs` で確認できます。

## データの出典と更新

公衆トイレのデータは、京都市オープンデータの[公衆トイレ一覧](https://data.city.kyoto.lg.jp/dataset/00307/)を利用しています。元データの更新日は2026年9月4日、ライセンスは [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) です。現行シートから項目を抽出し、ID と設備表記を変換しています。取得日時と元ファイルの SHA-256 は同梱データに記録しています。起動時に自動更新は行いません。

データを更新する場合は、公式ページから XLSX を取得し、元データの更新日を指定して変換します。

```bash
uv run --locked --no-env-file python scripts/import_kyoto_toilets.py .run/source-audit/toilets.xlsx src/kyoshift/data/kyoto-toilets.json --updated-on 2026-09-04
uv run --locked --no-env-file python scripts/check.py
```

実際の取得日時が分かる場合は `--retrieved-at` にタイムゾーン付きの日時を指定してください。省略時は取得日時を `null` とし、変換した時刻で補いません。

そのほかの場所のデータは、京都市と京都府のオープンデータ（CC BY 4.0）と OpenStreetMap（© OpenStreetMap contributors、[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)）を利用しています。歴史のデータは、立命館大学アート・リサーチセンターの平安京跡データベースと平安京区画ポリゴン（CC BY-SA）、[『日本歴史地名大系』施設・地点項目データセット](https://geoshape.ex.nii.ac.jp/nrct-poi/)（CODH作成、CC BY 4.0）、文化庁の[国指定文化財等データベース](https://kunishitei.bunka.go.jp/)（出典を記載すれば自由に利用可）を加工したものです。`src/kyoshift/data/places/` に出典ごとのファイルとして同梱し、それぞれのファイルに出典とライセンスを記録しています。次のコマンドで、公開元から取得し直します。読めない行がある場合や件数が大きく減った場合は、以前のファイルを残します。

```bash
uv run --locked --no-env-file python scripts/update_places.py
```

シェアサイクルの台数と天気予報は、別のコマンドで取得して `.run/live/` に保存します。API は保存したファイルを読むだけで、外部には接続しません。15分より古い台数と、発表から24時間を過ぎた予報は返しません。次の例は5分ごとに取得を続けます。

```bash
uv run --locked --no-env-file python scripts/update_live.py --every 300
```

収録したデータの一覧と扱いは[オープンデータの仕様](docs/specs/open-data.md)にまとめています。

市バスと地下鉄の時刻表は、[公共交通オープンデータセンター](https://www.odpt.org/)が提供する GTFS データです。公共交通オープンデータ基本ライセンスにより再配布できないため、リポジトリには含めていません。`.env` の `ODPT_AccessToken` にセンター用のアクセストークンを設定し、カタログに記載された公開日を指定して取得します。チャレンジ限定データ用のトークンは使えません。

```bash
uv run --locked --no-env-file python scripts/update_gtfs.py --feed kyoto-city-bus --date 20261217
uv run --locked --no-env-file python scripts/update_gtfs.py --feed kyoto-city-subway --date 20260703
uv run --locked --no-env-file python scripts/accept.py
```

検証に通ったデータだけを `.run/gtfs/` に保存し、失敗した場合は以前のデータを残します。反映するには API を再起動してください。地下鉄のデータは2027年3月12日までの利用としています。翌日以降は API が利用を止めるので、API を停止したうえで `.run/gtfs/kyoto-city-subway` と `.run/gtfs/.versions/` 内の対応するフォルダを削除してください。利用通知は API レスポンスの `sources` に含めています。アプリを公開する際は、利用者が確認できる場所に表示する必要があります。

荷物預かりは公式案内への参照、観光快適度は CSV の申込先の確認まで進めています。施設一覧・ロッカー満空情報・混雑予測値はまだ取り込んでいません。各データの確認結果と次の取得作業は [データソース一覧](docs/specs/data-sources.md) にまとめています。

## API を先に整備する

開発は次の順序で進めます。

1. 開発環境と検証基盤を整える。
2. データ構造と API 仕様を定義する。
3. データ接続、共通化、検索・判断処理、API を実装する。
4. 複数の利用例で API の受け入れ条件を確認する。
5. API を利用する Web UI を開発する。

API の段階ではリクエスト・レスポンスの具体例と自動テストで使い勝手を確認します。MCP 対応や別リポジトリへの分離は必要になった段階で検討します。詳しい方針は [API 基盤の開発方針](docs/specs/api-foundation.md) に記載しています。

## 開発の進め方

開発ルールは [AGENTS.md](AGENTS.md) から参照できます。詳しい手順は `docs/agents/`、必要な仕様書は `docs/specs/`、実装計画は [docs/plans/](docs/plans/mvp.md) にまとめ、小さな仕様と受け入れ条件に沿って実装とテストを進めます。

README は日本語、Issue・PR は英語で記載します。仕様書は簡潔な英語を基本とし、日本語のほうが正確に伝わる箇所には日本語を使います。
