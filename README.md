# KyoShift

京都の公共交通、荷物預かり、街の施設、観光地の混雑予測などをつなぎ、移動を支援するプロジェクトです。まず複数のアプリから利用できる API 基盤を整備し、その後に Web UI を開発します。

[公共交通オープンデータチャレンジ2026](https://challenge2026.odpt.org/)への出品に向けたプロジェクトです。

## 実現したいこと

既存の [KCB API](https://github.com/kmch4n/kcb_api) を起点に、公共交通と街の施設の情報を組み合わせます。特に、京都駅でスーツケースを預けてから目的地へ向かう場面を重視しています。

- 荷物の預け先への移動や受付にかかる時間を含めて、移動案を検討する。
- トイレなどの施設に立ち寄った後に乗れる便を探す。
- 観光地の混雑予測に合わせて、訪問時刻や移動案を比較する。

これらは実装候補です。初期の対応範囲は、データの利用条件や精度を確認しながら決めます。

API は複数の利用場面に対応する汎用性を持たせます。上の利用例は API の入出力や検索結果を検証するために使います。将来はモバイルアプリや MCP からの利用も想定しています。

## 現在の状態

API の開発環境と検証基盤を整備しています。FastAPI の最小構成と health check を用意し、データ接続や検索などの業務機能はこれから実装します。

開発は24時間稼働する Ubuntu Server 上で進めます。検証には外部 API や認証情報を使いません。

## セットアップと検証

Python 3.14.4 と [uv](https://docs.astral.sh/uv/getting-started/installation/) を使用します。CI の uv は `0.9.26` に固定しています。初回のセットアップには Python やパッケージを取得するためのネットワーク接続が必要です。

```bash
uv sync --locked
uv run --locked --no-env-file python scripts/check.py
```

検証コマンドは Ruff の lint・format チェック、mypy の型チェック、pytest を順に実行し、失敗した段階で終了します。ファイルの自動修正は行いません。GitHub Actions でも同じコマンドを実行します。

個別のテストや自動整形は次のコマンドで実行できます。

```bash
uv run --locked --no-env-file pytest tests/test_health.py
uv run --locked --no-env-file ruff format .
```

## ローカルで API を起動する

```bash
uv run --locked --no-env-file uvicorn kyoshift.api.app:create_app --factory --reload --host 127.0.0.1 --port 8092
```

- 動作確認：`http://127.0.0.1:8092/health`。正常時は `{"status": "ok"}` を返します。
- API ドキュメント：`http://127.0.0.1:8092/docs`。
- OpenAPI：`http://127.0.0.1:8092/openapi.json`。

health check はプロセスの応答確認です。外部データの取得状況や鮮度は確認しません。この段階では `.env` の設定は不要です。

## API を先に整備する

開発は次の順序で進めます。

1. 開発環境と検証基盤を整える。
2. データ構造と API 仕様を定義する。
3. データ接続、共通化、検索・判断処理、API を実装する。
4. 複数の利用例で API の受け入れ条件を確認する。
5. API を利用する Web UI を開発する。

API の段階ではリクエスト・レスポンスの具体例と自動テストで使い勝手を確認します。MCP 対応や別リポジトリへの分離は必要になった段階で検討します。詳しい方針は [API 基盤の開発方針](docs/specs/api-foundation.md) に記載しています。

## 開発の進め方

開発ルールは [AGENTS.md](AGENTS.md) から参照できます。詳しい手順は `docs/agents/`、必要な仕様書は `docs/specs/` にまとめ、小さな仕様と受け入れ条件に沿って実装とテストを進めます。

README は日本語、Issue・PR は英語で記載します。仕様書は簡潔な英語を基本とし、日本語のほうが正確に伝わる箇所には日本語を使います。
