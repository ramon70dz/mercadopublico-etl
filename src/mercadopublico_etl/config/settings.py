from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def find_project_root(start: Path | None = None) -> Path:
    """
    Sube desde 'start' buscando marcadores típicos del repo.
    Evita errores cuando el archivo está dentro de src/mercadopublico_etl/...
    """
    cur = start or Path(__file__).resolve()
    if cur.is_file():
        cur = cur.parent

    markers = {"requirements.txt", ".env", ".gitignore", "pyproject.toml"}
    for p in [cur, *cur.parents]:
        if any((p / m).exists() for m in markers):
            return p
    return Path(__file__).resolve().parents[3]


PROJECT_ROOT = find_project_root(Path(__file__).resolve())
load_dotenv(PROJECT_ROOT / ".env")


def _env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    return v if v not in (None, "") else default


def _env_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return str(v).strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    # --- Paths ---
    project_root: Path = PROJECT_ROOT
    src_dir: Path = PROJECT_ROOT / "src"

    data_dir: Path = PROJECT_ROOT / "data"
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    processed_dir: Path = PROJECT_ROOT / "data" / "processed"
    exports_dir: Path = PROJECT_ROOT / "data" / "exports"

    logs_dir: Path = PROJECT_ROOT / "logs"
    checkpoints_dir: Path = PROJECT_ROOT / "checkpoints"

    # --- MercadoPublico API ---
    mp_api_key: str = (
        _env("MP_API_KEY") or _env("MERCADOPUBLICO_API_KEY") or _env("TICKET") or ""
    )
    mp_base_url: str = (
        _env(
            "MP_BASE_URL",
            "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json",
        )
        or "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
    )

    mp_timeout: int = int(_env("MP_TIMEOUT", "30") or "30")
    mp_max_retries: int = int(_env("MP_MAX_RETRIES", "4") or "4")
    mp_retry_sleep_sec: float = float(_env("MP_RETRY_SLEEP_SEC", "2.0") or "2.0")

    # --- CSV/Bulk defaults ---
    csv_sep: str = _env("CSV_SEP", ",") or ","
    bulk_mode: str = _env("BULK_MODE", "upsert") or "upsert"
    id_field: str = _env("ID_FIELD", "ID") or "ID"

    # --- OpenSearch ---
    opensearch_url: str = (_env("OPENSEARCH_URL") or "").strip()
    opensearch_index: str = (_env("OPENSEARCH_INDEX") or "").strip()
    opensearch_user: str = (_env("OPENSEARCH_USER", "admin") or "admin").strip()
    # Acepta OPENSEARCH_PASS o OPENSEARCH_PASSWORD
    opensearch_password: str = (
        _env("OPENSEARCH_PASS") or _env("OPENSEARCH_PASSWORD") or ""
    ).strip()
    opensearch_verify_ssl: bool = _env_bool("OPENSEARCH_VERIFY_SSL", default=False)
    opensearch_timeout: int = int(_env("OPENSEARCH_TIMEOUT", "30") or "30")


settings = Settings()


def ensure_dirs() -> None:
    for p in (
        settings.data_dir,
        settings.raw_dir,
        settings.processed_dir,
        settings.exports_dir,
        settings.logs_dir,
        settings.checkpoints_dir,
    ):
        p.mkdir(parents=True, exist_ok=True)
