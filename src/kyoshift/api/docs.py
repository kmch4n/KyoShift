"""The description of the API: one page and its schema, behind a key."""

import base64
import binascii
import hashlib
import secrets
from collections.abc import Iterable, Mapping
from functools import cache
from html import escape
from importlib.resources import files
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import SecretStr

from kyoshift.api.reference import (
    ERRORS,
    JOURNEY_EXAMPLE,
    NOTICES,
    PLACE_FIELDS,
    SECTIONS,
    Endpoint,
)
from kyoshift.domain.places import CATEGORIES

FEATURES = {
    "wheelchair": "車いすで利用できる",
    "wheelchair_toilet": "車いす対応トイレ",
    "ostomate": "オストメイト対応",
    "baby_support": "ベビー対応（内容は不明）",
    "diaper_changing": "おむつ替え",
    "nursing_room": "授乳室",
    "customer_toilet": "客用トイレ",
    "stroller": "ベビーカー",
    "child_seat": "子ども用の椅子",
    "kids_space": "キッズスペース",
    "general_waste": "燃やすごみ",
    "recyclable_waste": "資源ごみ",
}
STYLE = files("kyoshift").joinpath("api/docs.css").read_text(encoding="utf-8")
STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": f"default-src 'none'; style-src 'sha256-{STYLE_HASH}'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
}


def given_key(header: str) -> bytes:
    """The password of HTTP Basic authentication; the user name does not matter."""
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "basic":
        return b""
    try:
        return base64.b64decode(value, validate=True).partition(b":")[2]
    except binascii.Error, ValueError:
        return b""


def limits(parameter: Mapping[str, Any]) -> str:
    """The schema's own limits in words, so that the page cannot disagree with it."""
    schema = parameter["schema"]
    kinds = [one for one in schema.get("anyOf", [schema]) if one.get("type") != "null"]
    kind = kinds[0]
    words = ["必須"] if parameter.get("required") else []
    if kind.get("type") == "array":
        words.append("繰り返し可")
        kind = kind["items"]
    low = kind.get("minimum", kind.get("exclusiveMinimum"))
    high = kind.get("maximum")
    if low is not None and high is not None:
        above = "より大きく" if "exclusiveMinimum" in kind else "以上"
        words.append(f"{low:g}{above}{high:g}以下")
    elif low is not None:
        words.append(f"{low:g}以上")
    if "maxLength" in kind:
        words.append(f"{kind['maxLength']}文字まで")
    if schema.get("default") is not None:
        words.append(f"省略すると{schema['default']:g}")
    return "、".join(words)


def table(caption: str, rows: Iterable[tuple[str, str, str]]) -> str:
    body = "".join(
        f'<tr><th scope="row"><code>{escape(name)}</code></th><td>{escape(text)}'
        f"{f'<small>{escape(more)}</small>' if more else ''}</td></tr>"
        for name, text, more in rows
    )
    return f"<table><caption>{escape(caption)}</caption><tbody>{body}</tbody></table>"


def codes(names: Mapping[str, str]) -> str:
    items = "".join(
        f"<li><code>{escape(code)}</code> {escape(name)}</li>"
        for code, name in names.items()
    )
    return f'<ul class="codes">{items}</ul>'


def described(endpoint: Endpoint, schema: Mapping[str, Any]) -> str:
    operation = schema["paths"][endpoint.path][endpoint.method.lower()]
    known = {one["name"]: limits(one) for one in operation.get("parameters", [])}
    parts = [
        f"<h3>{escape(endpoint.title)}</h3>",
        f'<p class="call"><code>{endpoint.method} {escape(endpoint.path)}</code></p>',
        f"<p>{escape(endpoint.text)}</p>",
    ]
    if endpoint.parameters:
        rows = [
            (name, text, known.get(name, ""))
            for name, text in endpoint.parameters.items()
        ]
        title = "送る JSON" if endpoint.method == "POST" else "指定できる項目"
        parts.append(table(title, rows))
    if endpoint.method == "POST":
        parts.append(f"<pre><code>{escape(JOURNEY_EXAMPLE)}</code></pre>")
    parts.append(table("返る主な項目", [(*one, "") for one in endpoint.answer]))
    parts += [
        f'<p>例：<a href="{escape(url)}">{escape(name)}</a></p>'
        for name, url in endpoint.examples
    ]
    return "".join(parts)


def page(schema: Mapping[str, Any]) -> str:
    extra = {
        "record": "場所の記録",
        "codes": "種類と設備のコード",
        "limits": "制限とエラー",
    }
    links = {**{one.id: one.title for one in SECTIONS}, **extra}
    menu = "".join(
        f'<li><a href="#{key}">{escape(title)}</a></li>' for key, title in links.items()
    )
    sections = ""
    for one in SECTIONS:
        inside = "".join(described(endpoint, schema) for endpoint in one.endpoints)
        sections += f'<section id="{one.id}"><h2>{escape(one.title)}</h2>{inside}'
        sections += "</section>"
    kinds = {str(key): name for key, name in CATEGORIES.items()}
    fields = [(name, text, "") for name, text in PLACE_FIELDS.items()]
    notices = "".join(f"<li>{escape(one)}</li>" for one in NOTICES)
    return (
        '<!doctype html><html lang="ja"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f"<title>KyoShift API の説明</title><style>{STYLE}</style></head>"
        '<body><div class="page"><header><h1>KyoShift API</h1>'
        "<p>京都の街歩きに役立つオープンデータを、1つの形式で返す API です。"
        "応答は JSON で、データの出典も一緒に返します。"
        '同じ内容は <a href="/openapi.json">OpenAPI の定義</a> でも取得できます。</p>'
        f'<nav aria-label="目次"><ul>{menu}</ul></nav></header><main>{sections}'
        f'<section id="record"><h2>{extra["record"]}</h2>'
        "<p>場所を返す項目は、出典が違っても同じ形です。値がないものは null です。</p>"
        f"{table('項目', fields)}</section>"
        f'<section id="codes"><h2>{extra["codes"]}</h2>'
        f"<h3>種類（category）</h3>{codes(kinds)}"
        f"<h3>設備（feature）</h3>{codes(FEATURES)}</section>"
        f'<section id="limits"><h2>{extra["limits"]}</h2><ul>{notices}</ul>'
        f"{table('エラー', [(*one, '') for one in ERRORS])}</section>"
        "</main></div></body></html>"
    )


def add_docs(app: FastAPI, key: SecretStr | None) -> None:
    """Serve both to whoever has the key, or to everybody when there is none."""

    def allowed(request: Request) -> None:
        if key is None:
            return
        given = given_key(request.headers.get("authorization", ""))
        if not secrets.compare_digest(given, key.get_secret_value().encode()):
            challenge = 'Basic realm="KyoShift API", charset="UTF-8"'
            raise HTTPException(
                401,
                detail={"code": "key_required"},
                headers={"WWW-Authenticate": challenge, "Cache-Control": "no-store"},
            )

    @cache
    def text() -> str:
        return page(app.openapi())

    locked = [Depends(allowed)]

    @app.get("/docs", include_in_schema=False, dependencies=locked)
    def docs() -> HTMLResponse:
        return HTMLResponse(text(), headers=HEADERS)

    @app.get("/openapi.json", include_in_schema=False, dependencies=locked)
    def openapi() -> JSONResponse:
        return JSONResponse(app.openapi(), headers=HEADERS)
