"""Serve the built page and the real API on synthetic feeds, for browser tests."""

import os
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from threading import Thread

import uvicorn
from two_feeds import write_two_feeds

from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.api.app import create_app
from kyoshift.domain.models import Coordinates, Equipment
from kyoshift.settings import Settings


def end_with(parent: int) -> None:
    """Never outlive the test run, even one that was killed."""
    while os.getppid() == parent:
        time.sleep(1)
    os._exit(1)


def main() -> None:
    Thread(target=end_with, args=(os.getppid(),), daemon=True).start()
    snapshot = load_snapshot()
    near, far, *_ = snapshot.facilities
    near = near.model_copy(
        update={
            "name": "試験公衆トイレ",
            "coordinates": Coordinates(latitude=35.0510, longitude=135.75),
            "opening_hours_text": "午前6時から午後9時",
            "equipment": Equipment(wheelchair=True, ostomate=False),
        }
    )
    far = far.model_copy(
        update={
            "name": "時間不明トイレ",
            "coordinates": Coordinates(latitude=35.0530, longitude=135.75),
            "opening_hours_text": None,
        }
    )
    more = [
        near.model_copy(
            update={
                "id": f"test:{n}",
                "name": f"遠い公衆トイレ{n}",
                "coordinates": Coordinates(
                    latitude=35.0540 + n / 10_000, longitude=135.75
                ),
            }
        )
        for n in range(1, 6)
    ]
    with tempfile.TemporaryDirectory() as folder:
        write_two_feeds(Path(folder))
        app = create_app(
            settings=Settings(
                _env_file=None,
                gtfs_dir=Path(folder),
                contact="contact@example.com",
                rate_limits=False,  # Every test comes from the same address.
            ),
            snapshot=snapshot.model_copy(update={"facilities": [near, far, *more]}),
            today=lambda: date(2026, 12, 23),
        )
        uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")


if __name__ == "__main__":
    main()
