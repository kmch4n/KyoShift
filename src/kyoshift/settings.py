"""Local configuration. The server needs no credentials."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from kyoshift.feeds import DEFAULT_FEED_DIR

DEFAULT_LIVE_DIR = Path(__file__).resolve().parents[2] / ".run" / "live"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KYOSHIFT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gtfs_dir: Path = DEFAULT_FEED_DIR
    live_dir: Path = DEFAULT_LIVE_DIR
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "dist"
    contact: str | None = None
    # Off unless asked for, so that a public installation cannot forget it.
    api_docs: bool = False
    rate_limits: bool = True
