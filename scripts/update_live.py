"""Fetch bicycle ports and the weather forecast into the files the API reads."""

import argparse
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
from pydantic import BaseModel

from kyoshift.adapters.live_feeds import (
    FORECAST_URL,
    GBFS,
    OPERATORS,
    WEATHER,
    parse_forecast,
    parse_ports,
)
from kyoshift.settings import Settings

AGENT = "open-data-import/1.0"
MAX_DOWNLOAD_BYTES = 30_000_000
MAX_SECONDS = 40  # For one answer, so that a slow provider leaves time for the rest.


def fetch(cl: httpx2.Client, url: str) -> Any:
    content = bytearray()
    end = time.monotonic() + MAX_SECONDS
    with cl.stream("GET", url) as answer:
        answer.raise_for_status()
        for chunk in answer.iter_bytes():
            content += chunk
            if len(content) > MAX_DOWNLOAD_BYTES:
                raise ValueError("the answer is over the size limit")
            if time.monotonic() > end:
                raise TimeoutError("the answer takes too long")
    return json.loads(content)


def write(path: Path, record: BaseModel) -> None:
    """Replace the file in one step, readable by the service's group."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record.model_dump(mode="json"), ensure_ascii=False, indent=4)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf-8", delete=False
    ) as pending:
        try:
            pending.write(text + "\n")
            pending.close()
            os.chmod(pending.name, 0o640)
            os.replace(pending.name, path)
        except BaseException:
            os.unlink(pending.name)
            raise


def bicycles(cl: httpx2.Client, name: str) -> BaseModel:
    base = f"{GBFS}/{OPERATORS[name]}"
    information = fetch(cl, f"{base}/station_information.json")
    return parse_ports(name, information, fetch(cl, f"{base}/station_status.json"))


def update(cl: httpx2.Client, folder: Path) -> int:
    """Each provider on its own: one failure leaves only its own file as it was."""
    jobs: dict[str, Callable[[], BaseModel]] = {
        WEATHER: lambda: parse_forecast(fetch(cl, FORECAST_URL)),
        **{name: lambda name=name: bicycles(cl, name) for name in OPERATORS},  # type: ignore[misc]
    }
    failed = 0
    for name, job in jobs.items():
        try:
            write(folder / f"{name}.json", job())
        except Exception as error:  # An answer can be wrong in any way.
            failed += 1
            print(f"{name}: not updated: {type(error).__name__}", file=sys.stderr)
    return failed


def main(
    argv: list[str] | None = None, transport: httpx2.BaseTransport | None = None
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Settings().live_dir)
    parser.add_argument(
        "--every", type=int, metavar="SECONDS", help="keep running, at least 60"
    )
    args = parser.parse_args(argv)
    if args.every is not None and args.every < 60:
        parser.error("the providers update once a minute; use 60 or more")
    with httpx2.Client(
        timeout=30, headers={"User-Agent": AGENT}, transport=transport
    ) as cl:
        while True:
            failed = update(cl, args.output)
            if args.every is None:
                return 1 if failed else 0
            time.sleep(args.every)


if __name__ == "__main__":
    raise SystemExit(main())
