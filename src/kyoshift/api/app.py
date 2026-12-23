"""Create the API without contacting external services."""

from collections.abc import Callable
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.api.guard import Guard
from kyoshift.api.routes import build_router
from kyoshift.api.web import add_web
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings
from kyoshift.transit import TransitData, load_transit


class HealthResponse(BaseModel):
    """Report process liveness, independently of data-source readiness."""

    status: Literal["ok"] = "ok"


def tokyo_today() -> date:
    return datetime.now(ZoneInfo("Asia/Tokyo")).date()


MAX_PROBLEMS = 20


def create_app(
    settings: Settings | None = None,
    snapshot: FacilitySnapshot | None = None,
    transit: TransitData | None = None,
    today: Callable[[], date] = tokyo_today,
) -> FastAPI:
    """Build an isolated application instance for serving or testing."""
    config = settings if settings is not None else Settings()
    facilities = snapshot if snapshot is not None else load_snapshot()
    timetable = transit if transit is not None else load_transit(config.gtfs_dir)

    app = FastAPI(
        title="KyoShift API",
        version="0.1.0",
        openapi_url="/openapi.json" if config.api_docs else None,
    )
    app.add_middleware(Guard, limited=config.rate_limits)
    app.include_router(build_router(facilities, timetable, today))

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

    add_web(app, config.web_dir, config.contact)

    return app
