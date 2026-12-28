"""Local configuration. The server needs no credentials of others."""

from pathlib import Path
from typing import Annotated

from pydantic import BeforeValidator, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from kyoshift.feeds import DEFAULT_FEED_DIR

DEFAULT_LIVE_DIR = Path(__file__).resolve().parents[2] / ".run" / "live"


# An empty line in the file means that there is no key.
DocsKey = Annotated[
    Annotated[SecretStr, Field(min_length=20)] | None,
    BeforeValidator(lambda value: value or None),
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KYOSHIFT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # A refused key must not reach the log.
    )

    gtfs_dir: Path = DEFAULT_FEED_DIR
    live_dir: Path = DEFAULT_LIVE_DIR
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "dist"
    contact: str | None = None
    # The description pages are off unless there is a key for them, or they are opened
    # to everybody, which is meant for local work.
    docs_key: DocsKey = None
    api_docs: bool = False
    rate_limits: bool = True
