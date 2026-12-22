"""Create the API without contacting external services at startup."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import httpx2
from fastapi import FastAPI
from pydantic import BaseModel

from kyoshift.adapters.kcb import KcbClient
from kyoshift.adapters.kyoto_toilets import load_snapshot
from kyoshift.api.routes import build_router
from kyoshift.domain.models import FacilitySnapshot
from kyoshift.settings import Settings


class HealthResponse(BaseModel):
    """Report process liveness, independently of data-source readiness."""

    status: Literal["ok"] = "ok"


def create_app(
    settings: Settings | None = None,
    snapshot: FacilitySnapshot | None = None,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build an isolated application instance for serving or testing."""
    config = settings if settings is not None else Settings()
    data = snapshot if snapshot is not None else load_snapshot()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.kcb_client = None
        if config.kcb_api_key and config.kcb_api_key.get_secret_value():
            async with httpx2.AsyncClient(
                base_url=str(config.kcb_base_url).rstrip("/") + "/",
                timeout=5.0,
                follow_redirects=False,
                trust_env=False,
                transport=transport,
            ) as cl:
                app.state.kcb_client = KcbClient(cl, config.kcb_api_key)
                yield
        else:
            yield

    app = FastAPI(title="KyoShift API", version="0.1.0", lifespan=lifespan)
    app.include_router(build_router(data))

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse()

    return app
