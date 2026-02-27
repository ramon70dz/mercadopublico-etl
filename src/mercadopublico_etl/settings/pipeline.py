# src/mp_etl/settings/pipeline.py
from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import Field, model_validator

from .base import MpBaseSettings


class PipelineMode(StrEnum):
    daily = "daily"
    bulk = "bulk"
    csv = "csv"


class PipelineSettings(MpBaseSettings):
    mode: PipelineMode = Field(default=PipelineMode.daily, alias="PIPELINE_MODE")
    csv_input_path: Path = Field(
        default=Path("./data/input.csv"), alias="CSV_INPUT_PATH"
    )

    @model_validator(mode="after")
    def _validate_mode(self):
        if self.mode == PipelineMode.csv:
            # no filesystem IO here (keep settings pure),
            # but we can validate non-empty / suffix, etc.
            if str(self.csv_input_path).strip() == "":
                raise ValueError(
                    "MP_CSV_INPUT_PATH is required when MP_PIPELINE_MODE=csv"
                )
        return self
