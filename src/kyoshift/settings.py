"""Local configuration; upstream secrets never appear in API responses."""

from pydantic import AnyHttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KYOSHIFT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    kcb_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8081/kcb_api/")
    kcb_api_key: SecretStr | None = None

    @field_validator("kcb_base_url")
    @classmethod
    def validate_base_url(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.username or value.password or value.query or value.fragment:
            raise ValueError("KCB URL must not contain credentials, query, or fragment")
        if value.scheme == "http" and value.host not in {
            "127.0.0.1",
            "localhost",
            "[::1]",
        }:
            raise ValueError("Remote KCB connections require HTTPS")
        return value
