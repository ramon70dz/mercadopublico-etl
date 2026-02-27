from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from mercadopublico_etl.settings.app import AppSettings, EnvName
from mercadopublico_etl.settings.base import redact_value
from mercadopublico_etl.settings.contracts import ContractsSettings
from mercadopublico_etl.settings.opensearch import OpenSearchSettings
from mercadopublico_etl.settings.pipeline import PipelineSettings


@dataclass(frozen=True)
class Settings:
    app: AppSettings
    opensearch: OpenSearchSettings
    pipeline: PipelineSettings
    contracts: ContractsSettings


def get_settings() -> Settings:
    app = AppSettings()
    opensearch = OpenSearchSettings()
    pipeline = PipelineSettings()
    contracts = ContractsSettings()

    # Cross-validation rules (environment-aware)
    if app.env == EnvName.prod and opensearch.verify_tls is False:
        raise ValueError(
            "In prod environment, MP_OS_VERIFY_TLS must be true "
            "(or explicitly documented as an exception)."
        )

    return Settings(
        app=app,
        opensearch=opensearch,
        pipeline=pipeline,
        contracts=contracts,
    )


def _model_to_dict(m) -> dict[str, Any]:
    return m.model_dump()


def settings_dump(redact_secrets: bool = True) -> dict[str, Any]:
    s = get_settings()

    raw: dict[str, Any] = {
        "app": _model_to_dict(s.app),
        "opensearch": _model_to_dict(s.opensearch),
        "pipeline": _model_to_dict(s.pipeline),
        "contracts": _model_to_dict(s.contracts),
    }

    if not redact_secrets:
        return raw

    redacted: dict[str, Any] = {}

    for section, values in raw.items():
        redacted_section: dict[str, Any] = {}
        for k, v in values.items():
            redacted_section[k] = redact_value(k, v)
        redacted[section] = redacted_section

    return redacted


def settings_fingerprint() -> str:
    """
    Stable SHA256 hash of configuration (excluding secrets).
    Useful for reproducibility and debugging.
    """
    d = settings_dump(redact_secrets=True)
    blob = json.dumps(d, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
