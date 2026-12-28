"""Keep the places that are open at a moment, and say how the others were judged."""

from collections import Counter
from datetime import datetime
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator, StringConstraints

from kyoshift.domain.hours import Holidays, State, state_at
from kyoshift.domain.models import Record
from kyoshift.domain.places import Match

OPENING_NOTICE = (
    "営業中かどうかは、公開された時間の文を読み取った結果です。古い情報や臨時休業が"
    "ありえます。読み取れない場所は opening の unknown に数え、結果には含めません。"
)


def _moment(text: str) -> str:
    found = datetime.fromisoformat(text)  # Refuses what does not exist.
    if not 1900 <= found.year <= 2200:
        raise ValueError("the year is out of range")
    return text


# Text, so that a number is never taken for seconds since 1970.
OpenAt = Annotated[
    str,
    Query(description="京都の日時。例：2026-12-29T17:00"),
    StringConstraints(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d$"),
    AfterValidator(_moment),
]


class OpeningCounts(Record):
    open: int
    closed: int
    unknown: int


def opened(
    found: list[Match], open_at: str, holidays: Holidays
) -> tuple[list[Match], OpeningCounts]:
    moment = datetime.fromisoformat(open_at)
    kept = []
    counts: Counter[State] = Counter()
    for match in found:
        schedule = match.place.schedule
        state: State = "unknown"
        if schedule is not None:
            state = state_at(schedule, moment, holidays)
        counts[state] += 1
        if state == "open":
            kept.append(match)
    return kept, OpeningCounts(
        open=counts["open"], closed=counts["closed"], unknown=counts["unknown"]
    )
