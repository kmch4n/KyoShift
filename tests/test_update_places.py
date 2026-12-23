"""Downloading and replacing place snapshots, without a network."""

from pathlib import Path
from urllib.parse import parse_qs

import httpx2
import pytest
import update_places

from kyoshift.adapters.place_sources import CatalogFile, CityFile, PlaceSource
from kyoshift.adapters.tables import read_table
from kyoshift.domain.models import SourceMetadata
from kyoshift.domain.places import Place, PlaceSnapshot


def parse(raw: object) -> list[Place]:
    assert isinstance(raw, list)
    return [
        Place(id=f"made:{row['ID']}", source_id="made", category="bench")
        for row in read_table(raw[0], ["ID"])
    ]


def source(origin: CityFile | CatalogFile) -> PlaceSource:
    metadata = SourceMetadata(
        id="made", title="m", publisher="m", url="u", attribution="a"
    )
    return PlaceSource(metadata, (origin,), parse)


CITY = source(CityFile("00001", r"一覧.*csv"))
PAGE = "https://creativecommons.org/licenses/by/4.0/" + "".join(
    f"<form action='../../resource/?id={number}' method='POST'>"
    f"<input name='upload_file' type='hidden' value='{name}'></form> 更新：{day} 10:00"
    for number, name, day in (
        (9, "一覧&amp;説明.pdf", "2026-09-09"),
        (8, "一覧&amp;新.csv", "2026-08-08"),
        (7, "一覧&amp;旧.csv", "2025-07-07"),
    )
)


def numbers(count: int) -> bytes:
    return "\n".join(["ID", *map(str, range(count))]).encode()


class City:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, text=PAGE)
        form = parse_qs(request.content.decode())
        assert request.url.params["id"] == "8"
        assert form["upload_file"] == ["一覧&新.csv"]
        return httpx2.Response(200, content=self.content)


def run(folder: Path, content: bytes, *options: str) -> int:
    return update_places.main(
        ["--output", str(folder), *options], [CITY], httpx2.MockTransport(City(content))
    )


def stored(folder: Path) -> PlaceSnapshot:
    return PlaceSnapshot.model_validate_json((folder / "made.json").read_bytes())


def test_the_newest_matching_file_is_used(tmp_path: Path) -> None:
    assert run(tmp_path, numbers(3)) == 0
    snapshot = stored(tmp_path)
    assert len(snapshot.places) == 3
    assert str(snapshot.source.updated_on) == "2026-08-08"
    assert snapshot.source.retrieved_at is not None


@pytest.mark.parametrize(
    "content",
    [b"", b"<html>", b"NAME\n1", b"ID\n1\n1", b"ID", numbers(6)]
    + [b"PK\x03\x04xx", b"ID\n" + b"1" * 200_000, "ID\n閉".encode("euc-jp")],
)
def test_doubtful_files_change_nothing(tmp_path: Path, content: bytes) -> None:
    run(tmp_path, numbers(10))
    before = stored(tmp_path)
    assert run(tmp_path, content) == 1
    assert stored(tmp_path) == before
    assert [path.name for path in tmp_path.iterdir()] == ["made.json"]


def test_a_changed_license_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(globals(), "PAGE", PAGE.replace("/by/", "/by-nc/"))
    assert run(tmp_path, numbers(3)) == 1
    assert list(tmp_path.iterdir()) == []


def test_shrinking_within_the_limit_or_on_purpose(tmp_path: Path) -> None:
    run(tmp_path, numbers(10))
    assert run(tmp_path, numbers(7)) == 0
    assert run(tmp_path, numbers(1), "--allow-shrink") == 0


@pytest.mark.parametrize(
    ("license_id", "formats", "code"),
    [
        ("cc-by-40-intl", ["XLSX", "csv"], 0),
        ("notspecified", ["CSV"], 1),
        ("cc-by-40-intl", ["CSV", "CSV"], 1),
    ],
)
def test_catalogue_license_and_file(
    tmp_path: Path, license_id: str, formats: list[str], code: int
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/file":
            return httpx2.Response(200, content=numbers(2))
        files = [
            {
                "format": name,
                "url": "https://data.bodik.jp/file",
                "last_modified": None,
                "created": "2026-01-02T03:04:05",
            }
            for name in formats
        ]
        result = {"license_id": license_id, "resources": files}
        return httpx2.Response(200, json={"result": result})

    chosen = source(CatalogFile("package"))
    transport = httpx2.MockTransport(answer)
    assert update_places.main(["--output", str(tmp_path)], [chosen], transport) == code
