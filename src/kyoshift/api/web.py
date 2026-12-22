"""Serve the built web page and the few facts only this installation knows."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.types import Scope

# The page loads nothing from other hosts and never appears inside another page.
CONTENT_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
    "img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
HEADERS = {
    "Content-Security-Policy": CONTENT_POLICY,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class SiteResponse(BaseModel):
    """Kept out of the repository, which is public."""

    contact: str | None


class Page(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(HEADERS)
        # Built files carry a hash in their names; the page itself does not.
        hashed = path.startswith("assets/") and response.status_code in (200, 304)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache"
        )
        return response


def add_web(app: FastAPI, folder: Path, contact: str | None) -> None:
    """Add the page after every API route. Without a build, only the API is served."""

    @app.get("/site.json", response_model=SiteResponse)
    async def site() -> SiteResponse:
        return SiteResponse(contact=contact)

    if (folder / "index.html").is_file():
        app.mount("/", Page(directory=folder, html=True), name="web")
