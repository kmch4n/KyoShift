"""Read published spreadsheets as text cells under checked headings."""

import csv
import io
import re
import unicodedata
import warnings
from collections.abc import Collection

from openpyxl import load_workbook

Row = dict[str, str]


class TableError(ValueError):
    """The published file no longer looks as expected."""


def clean(value: object) -> str:
    """One line of text; publishers mix line breaks, wide spaces and tabs."""
    if value is None:
        return ""
    return " ".join(re.sub(r"\\n|<br\s*/?>?", " ", str(value)).split())


def cells(raw: bytes) -> list[list[str]]:
    if raw[:2] == b"PK":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            try:
                rows = book.worksheets[0].iter_rows(values_only=True)
                return [[clean(value) for value in row] for row in rows]
            finally:
                book.close()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp932")
    return [[clean(value) for value in row] for row in csv.reader(io.StringIO(text))]


def heading(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).split())


def read_table(raw: bytes, required: Collection[str]) -> list[Row]:
    """Rows as dictionaries. Every required heading must appear exactly once."""
    rows = iter(cells(raw))
    names = [heading(value) for value in next(rows, [])]
    for name in required:
        if names.count(name) != 1:
            raise TableError(f"column {name} is missing or repeated")
    return [
        {name: value for name, value in zip(names, row, strict=False) if name}
        for row in rows
        if any(row)
    ]
