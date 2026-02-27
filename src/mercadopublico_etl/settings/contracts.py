# src/mp_etl/settings/contracts.py
from __future__ import annotations

from pydantic import Field

from .base import MpBaseSettings


class ContractsSettings(MpBaseSettings):
    # index names are part of your data contract
    index_licitaciones_items: str = Field(
        default="licitaciones-items", alias="INDEX_LICITACIONES_ITEMS"
    )
    mapping_version: str = Field(default="2026-02-24", alias="MAPPING_VERSION")
