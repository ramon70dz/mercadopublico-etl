from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Carga .env desde repo root (se asume que existe en raíz)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")


def _env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    return v if v not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    # --- Project paths ---
    project_root: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    processed_dir: Path = PROJECT_ROOT / "data" / "processed"
    exports_dir: Path = PROJECT_ROOT / "data" / "exports"
    logs_dir: Path = PROJECT_ROOT / "logs"
    checkpoints_dir: Path = PROJECT_ROOT / "checkpoints"

    # --- MercadoPublico ---
    mp_api_key: str = (
        _env("MP_API_KEY") or _env("MERCADOPUBLICO_API_KEY") or _env("TICKET") or ""
    )
    mp_base_url: str = _env(
        "MP_BASE_URL",
        "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json",
    )  # type: ignore
    mp_timeout: int = int(_env("MP_TIMEOUT", "30") or "30")
    mp_max_retries: int = int(_env("MP_MAX_RETRIES", "4") or "4")
    mp_retry_sleep_sec: float = float(_env("MP_RETRY_SLEEP_SEC", "2.0") or "2.0")

    # --- Bulk/OpenSearch ---
    bulk_mode: str = _env("BULK_MODE", "upsert") or "upsert"
    csv_sep: str = _env("CSV_SEP", ",") or ","
    id_field: str = _env("ID_FIELD", "ID") or "ID"


settings = Settings()


def ensure_dirs() -> None:
    for p in [
        settings.raw_dir,
        settings.processed_dir,
        settings.exports_dir,
        settings.logs_dir,
        settings.checkpoints_dir,
    ]:
        p.mkdir(parents=True, exist_ok=True)
