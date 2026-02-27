# src/mp_etl/settings/base.py
from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict


class MpBaseSettings(BaseSettings):
    """
    Base settings:
    - Loads env vars using prefix MP_
    - Loads .env by default (dev-friendly). CI/prod can still rely on env vars.
    """

    model_config = SettingsConfigDict(
        env_prefix="MP_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def redact_value(key: str, value: Any) -> Any:
    k = key.lower()
    if any(s in k for s in ("password", "secret", "token", "ticket", "key")):
        if value in (None, ""):
            return value
        return "***REDACTED***"
    return value
