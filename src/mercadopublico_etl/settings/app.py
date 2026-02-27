# src/mp_etl/settings/app.py
from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import Field, field_validator

from .base import MpBaseSettings


class EnvName(StrEnum):
    dev = "dev"
    test = "test"
    prod = "prod"


class AppSettings(MpBaseSettings):
    env: EnvName = Field(default=EnvName.dev, alias="ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    timezone: str = Field(default="America/Santiago", alias="TIMEZONE")

    data_dir: Path = Field(default=Path("./data"), alias="DATA_DIR")
    log_dir: Path = Field(default=Path("./logs"), alias="LOG_DIR")
    checkpoint_dir: Path = Field(default=Path("./checkpoints"), alias="CHECKPOINT_DIR")

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, v: str) -> str:
        return v.strip().upper()
