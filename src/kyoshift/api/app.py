"""Create the API without loading credentials or contacting external services."""

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Report process liveness, independently of data-source readiness."""

    status: Literal["ok"] = "ok"


def create_app() -> FastAPI:
    """Build an isolated application instance for serving or testing."""
    app = FastAPI(title="KyoShift API", version="0.1.0")

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse()

    return app
