# KyoShift

京都のオープンデータを1つにまとめた API です。観光地、トイレ、文化財、発掘調査の記録、シェアサイクルの台数、天気、市バスと地下鉄の時刻表などを、同じ形式で調べられます。

京都のデータは、市、府、国、大学などが別々の形式で公開しています。KyoShift はそれを読み取り、同じ場所の記録を結びつけ、位置や日時で探せるようにします。どのデータにも出典とライセンスを付けて返します。

<https://kyoshift.kmchan.jp> で公開しています。このページは API を使った最初の画面で、荷物預けやトイレの立ち寄りを入れた移動案を調べられます。

## API でできること

| エンドポイント | 内容 |
| --- | --- |
| `GET /v1/around` | ある地点の周辺にある場所、シェアサイクル、停留所と、天気をまとめて返す |
| `GET /v1/history` | ある地点の平安京での区画と、周辺の発掘記録、文化財、石碑などを返す |
| `GET /v1/places` | 場所を種類、設備、名称、位置、日時で探す |
| `GET /v1/places/{id}` | 1つの場所と、同じ場所の別の記録、境内の文化財、付属の設備を返す |
| `GET /v1/along` | 点を結んだ線の近くにある場所を、歩く順に返す |
| `GET /v1/categories` | 場所の種類と収録件数 |
| `GET /v1/seasons` | 桜の開花やかえでの紅葉など、京都で観測された季節の平年日と記録 |
| `GET /v1/bicycles` | 周辺のシェアサイクルのポートと台数 |
| `GET /v1/weather` | 京都府南部の天気予報 |
| `GET /v1/stops` | 市バスの停留所と地下鉄の駅を名称で探す |
| `POST /v1/journeys` | 最大3か所の立ち寄りを入れた移動案 |
| `GET /v1/sources` | すべてのデータの出典、ライセンス、更新日 |

次の例は、ローカルで起動した API に問い合わせます。

```bash
# 清水寺から八坂神社へ歩く途中のトイレとベンチ
curl 'http://127.0.0.1:8092/v1/along?point=34.9949,135.7850&point=35.0037,135.7786&category=toilet&category=bench'

# 二条城と、結びついた文化財の記録
curl 'http://127.0.0.1:8092/v1/places/kyoto-pref-sights:0000003459'

# 12月29日17時に入れる観光地
curl 'http://127.0.0.1:8092/v1/places?category=sight&open_at=2026-12-29T17:00'

# 京都駅の近くを出て、トイレに寄って金閣寺の近くへ向かう移動案
curl http://127.0.0.1:8092/v1/journeys --json '{"origin": {"lat": 34.9858, "lon": 135.7588}, "visits": [{"place": {"place_id": "kyoto-toilet:1"}, "minutes": 10}], "destination": {"lat": 35.0394, "lon": 135.7292}, "time": {"depart_after": "2027-01-15T10:00:00+09:00"}}'
```

すべての項目と例は、起動した API の `/docs` にあります。公開中のサイトではキーが必要で、キーはまだ配布していません。

### 結果を読むときの注意

- 0件は、収録したデータに載っていないという意味です。現地に無いとは限りません。
- `features` に載っていない設備は不明です。
- 開いているかどうかは、公開された時間の文から判断しています。読み取れない場所は「不明」に数えます。古い情報や臨時休業もあり得ます。
- 距離は直線距離です。徒歩の時間はそこから推定していて、川、階段、信号は考慮していません。
- 移動案は時刻表どおりに運行した場合のものです。遅延、運休、混雑は反映しません。

API は、ほかのサイトのページからの呼び出しを断り、同じ接続元からの回数を制限しています。詳しくは[公開時の制限](docs/specs/hosting.md#limits)を参照してください。

## 収録しているデータ

| 提供者 | データ | ライセンス |
| --- | --- | --- |
| 京都市 | トイレ、公共施設、石碑、ごみ箱、給水、授乳室、Wi-Fi、駐輪場、避難所 | CC BY 4.0 |
| 京都府 | 観光施設、子連れにやさしい店舗、AED | CC BY 4.0 |
| 文化庁 | 国指定文化財等データベース | 出典を記載すれば自由に利用可 |
| CODH | 『日本歴史地名大系』施設・地点項目データセット | CC BY 4.0 |
| 立命館大学アート・リサーチセンター | 平安京跡データベース、平安京区画ポリゴン | CC BY-SA |
| OpenStreetMap | ベンチ、水飲み場、ロッカー、展望地点など（© OpenStreetMap contributors） | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| 林正洋 | 京都鴨川の桜マップ | CC0 1.0 |
| 気象庁 | 生物季節観測、天気予報 | 公共データ利用規約など |
| 内閣府 | 国民の祝日 | 公共データ利用規約 |
| 公共交通オープンデータセンター | 市バスと地下鉄の時刻表、シェアサイクルの台数 | 提供元ごとの条件 |

出典ごとのファイルを `src/kyoshift/data/` に同梱し、それぞれに出典とライセンスを記録しています。時刻表は再配布できないため、リポジトリには含めていません。扱いの詳細は[オープンデータの仕様](docs/specs/open-data.md)、取得と更新の方法は[データの更新手順](docs/data-updates.md)にあります。

荷物預かりの場所と混雑予測は、データの利用条件を確認できていないため収録していません。確認の状況は[データソース一覧](docs/specs/data-sources.md)にまとめています。

## ローカルで動かす

Python 3.14.4 と [uv](https://docs.astral.sh/uv/getting-started/installation/) を使います。

```bash
uv sync --locked
KYOSHIFT_API_DOCS=true uv run --locked --no-env-file uvicorn kyoshift.api.app:create_app --factory --reload --host 127.0.0.1 --port 8092
```

<http://127.0.0.1:8092/docs> に API の説明が表示されます。`KYOSHIFT_API_DOCS=true` は、説明をキーなしで開くための設定です。公開する環境では使わず、`KYOSHIFT_DOCS_KEY` に20文字以上のキーを設定してください。どちらも設定しなければ、説明は表示されません。

場所、歴史、季節の API はこのまま使えます。停留所、移動案、シェアサイクル、天気には、[データの取得](docs/data-updates.md)が必要です。

画面も使う場合は、Node.js 22 と [pnpm](https://pnpm.io/ja/installation) を用意し、ビルドしてから API を起動してください。<http://127.0.0.1:8092/> で開けます。

```bash
pnpm --dir web install --frozen-lockfile
pnpm --dir web build
```

画面に載せる問い合わせ先は `.env` の `KYOSHIFT_CONTACT` に設定します。入力した場所や用事の名前は保存しません。画面を編集しながら確認する場合は、API を起動したまま `pnpm --dir web dev` を実行し、表示された URL を開いてください。

## 開発する

次のコマンドで、整形、型、テスト、画面のビルドとブラウザーテストをまとめて確認します。Google Chrome が必要です。GitHub Actions でも同じコマンドを実行します。外部の API や実際の認証情報は使いません。

```bash
uv run --locked --no-env-file python scripts/check.py
```

開発のルールは [AGENTS.md](AGENTS.md)、仕様は [docs/specs/](docs/specs/)、実装計画は [docs/plans/](docs/plans/) にあります。README は日本語、Issue と PR は英語で書きます。

[公共交通オープンデータチャレンジ2026](https://challenge2026.odpt.org/)への出品に向けたプロジェクトです。
