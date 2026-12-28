"""Create the API without contacting external services."""

from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from kyoshift.adapters.calendar_files import load_holidays, load_seasons
from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.adapters.live_feeds import LiveFiles
from kyoshift.adapters.place_files import NEVER_LINKED, load_blocks, load_places
from kyoshift.adapters.place_sources import toilets
from kyoshift.api.along import build_along_router
from kyoshift.api.docs import add_docs
from kyoshift.api.guard import Guard
from kyoshift.api.history import build_history_router
from kyoshift.api.places import build_place_router
from kyoshift.api.routes import build_router
from kyoshift.api.seasons import build_season_router
from kyoshift.api.web import add_web
from kyoshift.domain.heian import BlockSnapshot
from kyoshift.domain.links import Links
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.domain.places import PlaceIndex, PlaceSnapshot
from kyoshift.settings import Settings
from kyoshift.transit import TransitData, load_transit


class HealthResponse(BaseModel):
    """Report process liveness, independently of data-source readiness."""

    status: Literal["ok"] = "ok"


def tokyo_now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Tokyo"))


def tokyo_today() -> date:
    return tokyo_now().date()


MAX_PROBLEMS = 20


def create_app(
    settings: Settings | None = None,
    snapshot: FacilitySnapshot | None = None,
    transit: TransitData | None = None,
    today: Callable[[], date] = tokyo_today,
    places: Iterable[PlaceSnapshot] | None = None,
    now: Callable[[], datetime] = tokyo_now,
    blocks: BlockSnapshot | None = None,
) -> FastAPI:
    """Build an isolated application instance for serving or testing."""
    config = settings if settings is not None else Settings()
    facilities = snapshot if snapshot is not None else load_snapshot()
    timetable = transit if transit is not None else load_transit(config.gtfs_dir)

    others = places if places is not None else load_places()
    plan = blocks if blocks is not None else load_blocks()
    index = PlaceIndex([toilets(facilities), *others])
    links = Links(index, NEVER_LINKED)
    holidays, seasons = load_holidays(), load_seasons()
    beside = [plan.source, seasons.source, holidays.source]

    app = FastAPI(
        title="KyoShift API",
        version="0.1.0",
        openapi_url=None,  # Served by add_docs, behind a key.
    )
    app.add_middleware(Guard, limited=config.rate_limits)
    app.include_router(build_router(timetable, today, index, beside))
    app.include_router(
        build_place_router(
            index,
            LiveFiles(config.live_dir),
            timetable,
            today,
            now,
            links,
            holidays,
        )
    )
    app.include_router(build_along_router(index, holidays))
    app.include_router(build_season_router(seasons))
    app.include_router(build_history_router(index, plan))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: Exception) -> JSONResponse:
        """Say what is wrong without repeating what the traveller sent."""
        assert isinstance(error, RequestValidationError)
        problems = []
        for problem in error.errors()[:MAX_PROBLEMS]:
            where = list(problem["loc"])
            if problem["type"] == "extra_forbidden":
                where.pop()  # An unknown field's name is the sender's own text.
            problems.append(
                {"type": problem["type"], "loc": where, "msg": problem["msg"]}
            )
        return JSONResponse({"detail": problems}, status_code=422)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse()

    if config.api_docs or config.docs_key is not None:
        add_docs(app, None if config.api_docs else config.docs_key)
    add_web(app, config.web_dir, config.contact)

    return app
