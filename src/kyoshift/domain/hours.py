"""Published opening times: read completely or not at all, and judged for a moment."""

import re
import unicodedata
from collections.abc import Collection
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import Field

from kyoshift.domain.models import Record, SourceMetadata

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
KANJI = "月火水木金土日"
OnHoliday = Literal["closed", "open", "next_day", "next_weekday"]
Undated = Literal["year_end", "obon"]
State = Literal["open", "closed", "unknown"]


class WeeklyClosure(Record):
    weekday: Weekday
    # Which ones of the month; every week when empty.
    weeks: list[int] = Field(default_factory=list)
    on_holiday: OnHoliday = "closed"


class DateSpan(Record):
    """Days of every year as MM-DD, both included; it may pass New Year."""

    first: str
    last: str

    def covers(self, day: date) -> bool:
        key = f"{day:%m-%d}"
        if self.first <= self.last:
            return self.first <= key <= self.last
        return key >= self.first or key <= self.last


class Schedule(Record):
    opens: str
    closes: str
    closes_next_day: bool = False
    last_entry: str | None = None
    closed_weekdays: list[WeeklyClosure] = Field(default_factory=list)
    closed_on_holidays: bool = False
    closed_dates: list[DateSpan] = Field(default_factory=list)
    undated: list[Undated] = Field(default_factory=list)
    closing_days_stated: bool = True


class Holidays(Record):
    source: SourceMetadata
    original_sha256: list[str]
    first_year: int
    last_year: int
    days: frozenset[date]

    def __len__(self) -> int:
        return len(self.days)


UNDATED: dict[Undated, DateSpan] = {
    "year_end": DateSpan(first="12-25", last="01-07"),
    "obon": DateSpan(first="08-10", last="08-18"),
}

# Reading ------------------------------------------------------------------------

LATEST_CLOSE = 6 * 60  # A closing time before the opening is next morning, or wrong.
LATEST_UNMARKED = 2 * 60  # Without a word such as `翌`.
TIME = r"(?:(午前|午後|翌)?(\d{1,2})(?::(\d\d)|時(?:(\d{1,2})分)?))"
# After the last order a visitor is too late as well.
ENTRY = (
    r"(?:(?:最終)?(?:入館|入場|入園|入城|入苑|拝観|参拝|受付)(?:受付|終了)*"
    r"|ラストオーダー|L\.?O\.?)"
)
HOURS = re.compile(
    rf"(?:営業時間|開館時間|開園時間|拝観時間|Mo-Su)?:?{TIME}(?:~|から){TIME}(?:まで)?"
    rf"(?:\({ENTRY}(?:は|:)?{TIME}(?:まで|終了)?\))?"
    r"(?:営業時間は変更になる場合がございます)?"
)
ALL_DAY = re.compile(
    r"24時間(?:営業)?|24H|24/7|終日|0{1,2}[:時](?:00)?~(?:24[:時](?:00)?|0{1,2}:00)"
    r"(?:\(24時間営業\))?"
)
NEVER_CLOSED = re.compile(r"なし|無し|無|無休|年中無休")
DAY = r"(\d{1,2})(?:/|月)(\d{1,2})日?"
SPAN = rf"{DAY}(?:~{DAY}(?:まで)?)?"
HOLIDAY = r"(?:国民の)?(?:祝日|祝祭日|祭日|休日)(?:[・、](?:振替)?休日)?"
SHIFT = re.compile(
    rf"\((?:[{KANJI}]曜日?が)?{HOLIDAY}(?:の(?:場合|時|とき)は?|は|に?(?:当|あ)たる"
    r"(?:場合|時|とき)は)(?:その)?(翌日|翌平日|次の平日|(?:開館|開園|営業)"
    r"(?:[、し]*翌(?:平)?日(?:に|は)?(?:休館|閉館|休園|休業))?)\)"
)
EXCEPT = re.compile(rf"\({HOLIDAY}(?:を|は)?除く\)")
WEEKLY = re.compile(
    rf"(?:毎週?)?(?:第([1-5])((?:[・、,]第?[1-5])*))?(?:([{KANJI}])曜日?"
    rf"|([{KANJI}])(?=[・、,](?:[{KANJI}][・、,])*(?:[{KANJI}]曜|祝)))"
)
SHORT_WEEKDAYS = re.compile(rf"([{KANJI}]{{2,6}})(祝日?)?(?![{KANJI}曜])")
HOLIDAYS = re.compile(r"国民の祝日|祝日|祝祭日|祭日|祝・休日|祝休日|祝(?![日祭])")
YEAR_END = re.compile(rf"年末年始(?:\({SPAN}\)|{SPAN})?")
BETWEEN = re.compile(r"[、,・]?(?:及び|および|と)?")


def plain(text: str) -> str:
    """One spelling for widths, dashes and spaces."""
    text = "".join(unicodedata.normalize("NFKC", text).split())
    return re.sub(r"[〜～~∼\-−–—ー](?=\d|翌|午)", "~", text)


def _minutes(parts: tuple[str | None, ...]) -> int | None:
    half, hour, colon, spoken = parts
    minutes = int(hour or 0) * 60 + int(colon or spoken or 0)
    if int(colon or spoken or 0) > 59 or minutes > 24 * 60:
        return None
    if half in ("午前", "午後"):
        if minutes > 12 * 60:
            return None
        return minutes + (12 * 60 if half == "午後" else 0)
    return minutes + (24 * 60 if half == "翌" else 0)


def _clock(minutes: int) -> str:
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


def read_hours(text: str) -> Schedule | None:
    text = plain(text)
    if ALL_DAY.fullmatch(text):
        return Schedule(opens="00:00", closes="00:00", closes_next_day=True)
    found = HOURS.fullmatch(text)
    if found is None:
        return None
    parts = found.groups()
    opens, closes = _minutes(parts[:4]), _minutes(parts[4:8])
    entry = _minutes(parts[8:]) if parts[9] else None
    if opens is None or closes is None or opens >= 24 * 60:
        return None
    if closes <= opens:
        marked = parts[4] in ("午前", "翌")
        # `午前9時～5時` and `10時～5時` mean the afternoon, or are mistakes.
        if closes > (LATEST_CLOSE if marked else LATEST_UNMARKED):
            return None
        if closes and parts[0] in ("午前", "午後") and not marked:
            return None
        closes += 24 * 60
    if closes > 24 * 60 + LATEST_CLOSE or closes - opens > 24 * 60:
        return None
    if parts[9] and (entry is None or not opens < entry <= closes):
        return None
    return Schedule(
        opens=_clock(opens),
        closes=_clock(closes),
        closes_next_day=closes >= 24 * 60,
        last_entry=None if entry is None else _clock(entry),
    )


def _span(parts: tuple[str | None, ...]) -> DateSpan | None:
    month, day, last_month, last_day = parts
    ends = [(month, day), (last_month or month, last_day or day)]
    try:  # A leap year, so that 29 February is a day.
        first, last = (f"{date(2024, int(m or 0), int(d or 0)):%m-%d}" for m, d in ends)
    except ValueError:
        return None
    return DateSpan(first=first, last=last)


def read_closing_days(text: str) -> Schedule | None:
    """Only the closing days of the result count."""
    text = re.sub(r"^(?:休日|定休日|休館日|休園日):", "", plain(text))
    weekly: list[WeeklyClosure] = []
    dates: list[DateSpan] = []
    undated: list[Undated] = []
    holidays = False
    if NEVER_CLOSED.fullmatch(text):
        text = ""
    elif not text:
        return None
    while text:
        if found := YEAR_END.match(text):
            groups = found.groups()
            named = groups[:4] if groups[0] else groups[4:]
            if named[0] is None:
                undated.append("year_end")
            elif (span := _span(named)) is not None:
                dates.append(span)
            else:
                return None
        elif found := re.match("元[日旦]", text):
            dates.append(DateSpan(first="01-01", last="01-01"))
        elif found := re.match(SPAN, text):
            if (span := _span(found.groups())) is None:
                return None
            dates.append(span)
        elif found := WEEKLY.match(text):
            first, more, one, other = found.groups()
            weeks = [int(first)] if first else []
            weeks += [int(week) for week in re.findall(r"\d", more or "")]
            closure = WeeklyClosure(
                weekday=WEEKDAYS[KANJI.index(one or other)], weeks=weeks
            )
            text = text[found.end() :]
            if found := SHIFT.match(text) or EXCEPT.match(text):
                if weekly:  # Which of the days the rule is for would be a guess.
                    return None
                rule = found[1] if found.re is SHIFT else ""
                shifted: OnHoliday = "open"
                if "平日" in rule:
                    shifted = "next_weekday"
                elif "翌日" in rule:
                    shifted = "next_day"
                closure = closure.model_copy(update={"on_holiday": shifted})
                text = text[found.end() :]
            weekly.append(closure)
            found = None
        elif found := SHORT_WEEKDAYS.match(text):
            weekly += [
                WeeklyClosure(weekday=WEEKDAYS[KANJI.index(one)]) for one in found[1]
            ]
            holidays = holidays or found[2] is not None
        elif found := HOLIDAYS.match(text):
            holidays = True
        elif found := re.match("お?盆", text):
            undated.append("obon")
        else:
            return None
        if found is not None:
            text = text[found.end() :]
        if text:
            between = BETWEEN.match(text)
            if not between or not between[0] or between.end() == len(text):
                return None
            text = text[between.end() :]
    return Schedule(
        opens="00:00",
        closes="00:00",
        closed_weekdays=weekly,
        closed_on_holidays=holidays,
        closed_dates=dates,
        undated=undated,
    )


SHUT = re.compile(r"休[館業園止]|閉[館業園鎖店]|廃業|改修中|工事中")


def read_schedule(
    hours_text: str | None, closed_text: str | None, has_closing_days: bool = True
) -> Schedule | None:
    """Both texts together. A source may have no field for closing days at all."""
    hours = read_hours(hours_text) if hours_text else None
    if hours is None:
        return None
    if not has_closing_days:
        return hours.model_copy(update={"closing_days_stated": False})
    days = read_closing_days(closed_text) if closed_text else None
    if days is None:
        return None
    kept = ("closed_weekdays", "closed_on_holidays", "closed_dates", "undated")
    return hours.model_copy(update={name: getattr(days, name) for name in kept})


# Judging ------------------------------------------------------------------------


def _due(closure: WeeklyClosure, day: date) -> bool:
    if WEEKDAYS[day.weekday()] != closure.weekday:
        return False
    return not closure.weeks or (day.day - 1) // 7 + 1 in closure.weeks


def _weekly_state(closure: WeeklyClosure, day: date, days: Collection[date]) -> State:
    if _due(closure, day):
        return "open" if day in days and closure.on_holiday != "closed" else "closed"
    if closure.on_holiday == "next_day":
        # When the next day is a holiday too, the closing day may move further.
        before = day - timedelta(days=1)
        sure = day not in days
        while before in days:
            if _due(closure, before):
                return "closed" if sure else "unknown"
            sure = False
            before -= timedelta(days=1)
    if closure.on_holiday == "next_weekday" and day not in days and day.weekday() < 5:
        before = day - timedelta(days=1)
        while before in days or before.weekday() >= 5:
            if _due(closure, before) and before in days:
                return "closed"
            before -= timedelta(days=1)
    return "open"


def day_state(schedule: Schedule, day: date, holidays: Holidays) -> State:
    if any(span.covers(day) for span in schedule.closed_dates):
        return "closed"
    ruled = [one for one in schedule.closed_weekdays if one.on_holiday != "closed"]
    if (ruled or schedule.closed_on_holidays) and not (
        holidays.first_year <= day.year <= holidays.last_year
    ):
        return "unknown"
    states: set[State] = {
        _weekly_state(one, day, holidays.days) for one in schedule.closed_weekdays
    }
    if "closed" in states or (schedule.closed_on_holidays and day in holidays.days):
        return "closed"
    vague = any(UNDATED[name].covers(day) for name in schedule.undated)
    return "unknown" if vague or "unknown" in states else "open"


def _of_day(text: str) -> int:
    return int(text[:2]) * 60 + int(text[3:])


def state_at(schedule: Schedule, moment: datetime, holidays: Holidays) -> State:
    """Whether a visitor can go in at a local time, by the published texts."""
    minute = moment.hour * 60 + moment.minute
    opens, closes = _of_day(schedule.opens), _of_day(schedule.closes)
    closes += 24 * 60 if schedule.closes_next_day else 0
    if schedule.last_entry is not None:
        entry = _of_day(schedule.last_entry)
        # The last entry itself still counts.
        closes = min(closes, (entry if entry > opens else entry + 24 * 60) + 1)
    states: set[State] = set()
    for back in (0, 1):  # After midnight, the day before may still be open.
        if opens <= minute + back * 24 * 60 < closes:
            day = moment.date() - timedelta(days=back)
            states.add(day_state(schedule, day, holidays))
    if "open" in states:
        return "open"
    return "unknown" if "unknown" in states else "closed"
