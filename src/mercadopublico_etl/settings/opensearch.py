# src/mp_etl/settings/opensearch.py
from __future__ import annotations

from pydantic import Field, field_validator, model_validator

from .base import MpBaseSettings


class OpenSearchSettings(MpBaseSettings):
    hosts: list[str] = Field(default=["http://localhost:9200"], alias="OS_HOSTS")
    user: str = Field(default="admin", alias="OS_USER")
    password: str = Field(default="admin", alias="OS_PASSWORD")

    verify_tls: bool = Field(default=False, alias="OS_VERIFY_TLS")
    timeout_seconds: int = Field(default=30, alias="OS_TIMEOUT_SECONDS")

    upsert_mode: bool = Field(default=True, alias="OS_UPSERT_MODE")
    auto_create_index: bool = Field(default=True, alias="OS_AUTO_CREATE_INDEX")

    bulk_chunk_size: int = Field(default=500, alias="OS_BULK_CHUNK_SIZE")
    bulk_flush_interval_seconds: int = Field(
        default=5, alias="OS_BULK_FLUSH_INTERVAL_SECONDS"
    )

    # optional: enforce TLS in prod via cross-settings check in get_settings()

    @field_validator("hosts", mode="before")
    @classmethod
    def _parse_hosts(cls, v):
        # Accept:
        # - "http://a:9200" (string)
        # - "http://a:9200,http://b:9200" (csv string)
        # - ["http://a:9200", ...]
        if isinstance(v, str):
            items = [x.strip() for x in v.split(",") if x.strip()]
            return items
        return v

    @model_validator(mode="after")
    def _validate_bulk(self):
        if self.bulk_chunk_size <= 0:
            raise ValueError("MP_OS_BULK_CHUNK_SIZE must be > 0")
        if self.timeout_seconds <= 0:
            raise ValueError("MP_OS_TIMEOUT_SECONDS must be > 0")
        return self
