"""Downloading and replacing place snapshots, without a network."""

from pathlib import Path
from urllib.parse import parse_qs

import httpx2
import pytest
import update_places

from kyoshift.adapters.history_sources import BlockSource
from kyoshift.adapters.place_sources import (
    CatalogFile,
    CityFile,
    FreeFile,
    HeritageSearch,
    Layer,
    LinkedFile,
    Origin,
    PlaceSource,
)
from kyoshift.adapters.tables import read_table
from kyoshift.domain.heian import BlockSnapshot, HeianBlock
from kyoshift.domain.models import Coordinates, SourceMetadata
from kyoshift.domain.places import Place, PlaceSnapshot


def parse(raw: object) -> list[Place]:
    assert isinstance(raw, list)
    return [
        Place(id=f"made:{row['ID']}", source_id="made", category="bench")
        for row in read_table(raw[0], ["ID"])
    ]


def source(origin: Origin) -> PlaceSource:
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


@pytest.mark.parametrize(
    ("license_link", "names", "code"),
    [
        ("/by/", ["20250101", "20261118", "20260101"], 0),
        ("/by-nc/", ["20261118"], 1),
        ("/by/", [], 1),
    ],
)
def test_the_newest_linked_file(
    tmp_path: Path, license_link: str, names: list[str], code: int
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/set/":
            links = "".join(f'<a href="files/a-{name}.csv">' for name in names)
            license_url = f"https://creativecommons.org/licenses{license_link}4.0/"
            return httpx2.Response(200, text=license_url + links)
        assert request.url.path == "/set/files/a-20261118.csv"
        return httpx2.Response(200, content=numbers(2))

    chosen = source(LinkedFile("https://example.org/set/", r"files/a-(\d{8})\.csv"))
    transport = httpx2.MockTransport(answer)
    assert update_places.main(["--output", str(tmp_path)], [chosen], transport) == code
    if code == 0:
        assert str(stored(tmp_path).source.updated_on) == "2026-11-18"


def corner(latitude: float) -> Coordinates:
    return Coordinates(latitude=latitude, longitude=135)


@pytest.mark.parametrize(
    ("terms", "code"),
    [("<b>CC-BY -SA</b>", 0), ("CC-BY-NC", 1), (None, 1)],
)
def test_a_map_layer_needs_its_license(
    tmp_path: Path, terms: str | None, code: int
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/区画/FeatureServer":
            return httpx2.Response(200, json={"serviceItemId": "abc"})
        if request.url.host == "www.arcgis.com":
            assert request.url.path.endswith("/items/abc")
            about = {"description": terms, "licenseInfo": None, "modified": 0}
            return httpx2.Response(200, json=about)
        assert request.url.path == "/区画/FeatureServer/4/query"
        assert request.url.params["outFields"] == "id,内容"
        return httpx2.Response(200, content=b"raw")

    def blocks(raw: object) -> list[HeianBlock]:
        assert raw == [b"raw"]
        return [HeianBlock(name="b", corners=[corner(35), corner(36), corner(37)])]

    layer = Layer("https://example.org/区画/FeatureServer", 4, ("id", "内容"))
    chosen = BlockSource(CITY.metadata, (layer,), blocks)
    transport = httpx2.MockTransport(answer)
    for _ in range(2):  # The second run also reads the file of the first.
        options = ["--output", str(tmp_path)]
        assert update_places.main(options, [chosen], transport) == code
    if code == 0:
        content = (tmp_path / "made.json").read_bytes()
        found = BlockSnapshot.model_validate_json(content)
        assert len(found) == 1 and str(found.source.updated_on) == "1970-01-01"


@pytest.mark.parametrize(
    ("page", "content", "code"),
    [
        ('<input name="_csrfToken" autocomplete="off" value="ab12"/>', None, 0),
        ("<p>maintenance</p>", None, 1),
        ('<input name="_csrfToken" value="ab12"/>', b"\r\n<html>", 1),
    ],
)
def test_the_csv_button_of_the_heritage_site(
    tmp_path: Path, page: str, content: bytes | None, code: int
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, text=page)
        form = parse_qs(request.content.decode())
        assert request.url.path == "/utile/csv-list"
        assert form["_csrfToken"] == ["ab12"] and form["freeword"] == ["京都市北区"]
        return httpx2.Response(200, content=content or numbers(2))

    chosen = source(HeritageSearch("京都市北区"))
    transport = httpx2.MockTransport(answer)
    assert update_places.main(["--output", str(tmp_path)], [chosen], transport) == code


def test_a_refusal_ends_the_update_of_a_source(tmp_path: Path) -> None:
    asked = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request.url.path)
        return httpx2.Response(403)

    files = (HeritageSearch("京都市北区"), HeritageSearch("京都市南区"))
    chosen = PlaceSource(CITY.metadata, files, parse)
    transport = httpx2.MockTransport(answer)
    assert update_places.main(["--output", str(tmp_path)], [chosen], transport) == 1
    assert asked == ["/bsys/index"]


@pytest.mark.parametrize(
    ("page", "code"),
    [
        ('<a href="a.csv">a</a> <a href="//x/publicdomain/zero/1.0/">CC0</a>', 0),
        ('<a href="a.csv">a</a> <a href="//x/licenses/by/4.0/">BY</a>', 1),
        ('<a href="b.csv">b</a> <a href="//x/publicdomain/zero/1.0/">CC0</a>', 1),
    ],
)
def test_a_free_file_needs_its_dedication(tmp_path: Path, page: str, code: int) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/a.csv":
            return httpx2.Response(200, content=numbers(2))
        return httpx2.Response(200, text=page)

    one = source(FreeFile("https://trees.example/", "a.csv"))
    transport = httpx2.MockTransport(answer)
    assert update_places.main(["--output", str(tmp_path)], [one], transport) == code
    assert (tmp_path / "made.json").exists() is (code == 0)
