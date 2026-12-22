"""Bounded read-only KCB requests with sanitized upstream failures."""

from datetime import UTC, datetime
from typing import Literal

import httpx2
from pydantic import BaseModel, Field, SecretStr, ValidationError, model_validator

from kyoshift.domain.models import Name, SourceMetadata, Stop, StopResponse

KCB_SOURCE = SourceMetadata(
    id="kcb-api",
    title="Kyoto City Bus API",
    publisher="京都市交通局 / 公共交通オープンデータセンター / kmch4n",
    url="https://github.com/kmch4n/kcb_api",
    license_name="公共交通オープンデータ基本ライセンス（元データ）",
    license_url="https://www.odpt.org/",
    attribution="KCB API / 公共交通オープンデータセンター / 京都市交通局",
    notices=[
        "本アプリケーション等が利用する公共交通データは、公共交通オープンデータセンターにおいて提供されるものです。",
        "公共交通事業者により提供されたデータを元にしていますが、必ずしも正確・完全なものとは限りません。",
        "本アプリケーションの表示内容について、公共交通事業者への直接の問合せは行わないでください。",
    ],
)


class UpstreamError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(code)


class KcbStop(BaseModel):
    stop_name: Name
    stop_ids: list[Name] = Field(min_length=1)


class KcbStopPayload(BaseModel):
    success: Literal[True]
    count: int = Field(ge=0)
    stops: list[KcbStop] = Field(max_length=50)

    @model_validator(mode="after")
    def validate_count(self) -> KcbStopPayload:
        if self.count != len(self.stops):
            raise ValueError("KCB count does not match its stops")
        return self


class KcbClient:
    def __init__(self, cl: httpx2.AsyncClient, api_key: SecretStr) -> None:
        self.cl = cl
        self.api_key = api_key

    async def search_stops(self, query: str, limit: int) -> StopResponse:
        try:
            response = await self.cl.get(
                "stops/search",
                params={"q": query, "limit": limit},
                headers={"X-API-Key": self.api_key.get_secret_value()},
            )
            response.raise_for_status()
            payload = KcbStopPayload.model_validate_json(response.content)
            if len(payload.stops) > limit:
                raise ValueError("KCB returned more stops than requested")
        except httpx2.TimeoutException:
            raise UpstreamError(504, "upstream_timeout") from None
        except httpx2.HTTPError, ValidationError, ValueError:
            raise UpstreamError(502, "upstream_error") from None
        return StopResponse(
            data=[
                Stop(name=stop.stop_name, platform_ids=stop.stop_ids)
                for stop in payload.stops
            ],
            total=payload.count,
            source=KCB_SOURCE.model_copy(update={"retrieved_at": datetime.now(UTC)}),
        )
