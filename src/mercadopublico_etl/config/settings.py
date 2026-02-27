from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _detect_project_root() -> Path:
    """
    settings.py suele estar en:
      <repo>/src/mercadopublico_etl/config/settings.py

    Detectamos la raíz buscando pyproject.toml hacia arriba.
    """
    here = Path(__file__).resolve()
    for i in range(8):
        try:
            cand = here.parents[i]
        except IndexError:
            break
        if (cand / "pyproject.toml").exists():
            return cand
    return Path.cwd()


PROJECT_ROOT = _detect_project_root()

# Cargar .env desde la raíz del repo (si existe)
load_dotenv(PROJECT_ROOT / ".env")


def _set_if_missing(env_name: str, value: str | None) -> None:
    if not value:
        return
    if os.getenv(env_name) in (None, ""):
        os.environ[env_name] = value


def _apply_legacy_env_aliases() -> None:
    """
    Bridge de compatibilidad:
    Convierte variables legacy (históricas) a las nuevas MP_* usadas por mercadopublico_etl.settings.

    Legacy -> Nuevo (ejemplos):
      MP_API_KEY -> MP_API_TICKET
      OPENSEARCH_URL -> MP_OS_HOSTS
      OPENSEARCH_INDEX -> MP_INDEX_LICITACIONES_ITEMS
      OPENSEARCH_USER -> MP_OS_USER
      OPENSEARCH_PASS/OPENSEARCH_PASSWORD -> MP_OS_PASSWORD
      OPENSEARCH_VERIFY_SSL -> MP_OS_VERIFY_TLS
    """
    # --- Mercado Público ---
    _set_if_missing("MP_API_TICKET", os.getenv("MP_API_KEY"))

    # --- OpenSearch (legacy sin prefijo MP_) ---
    _set_if_missing("MP_OS_HOSTS", os.getenv("OPENSEARCH_URL"))
    _set_if_missing("MP_INDEX_LICITACIONES_ITEMS", os.getenv("OPENSEARCH_INDEX"))
    _set_if_missing("MP_OS_USER", os.getenv("OPENSEARCH_USER"))
    _set_if_missing(
        "MP_OS_PASSWORD",
        os.getenv("OPENSEARCH_PASS") or os.getenv("OPENSEARCH_PASSWORD"),
    )

    # Legacy: OPENSEARCH_VERIFY_SSL=false  => Nuevo: MP_OS_VERIFY_TLS=false
    _set_if_missing("MP_OS_VERIFY_TLS", os.getenv("OPENSEARCH_VERIFY_SSL"))


_apply_legacy_env_aliases()


@dataclass(frozen=True)
class Settings:
    # Paths
    project_root: Path
    src_dir: Path

    # Data (inputs / sample)
    data_dir: Path

    # Runtime (estado / outputs) - NO versionar
    runtime_dir: Path
    processed_dir: Path
    exports_dir: Path
    logs_dir: Path
    checkpoints_dir: Path
    manifests_dir: Path

    # Mercado Público (config "base")
    mp_api_key: str
    mp_api_base: str  # ej: https://api.mercadopublico.cl/servicios/v1/publico
    mp_base_url: str  # endpoint completo licitaciones.json
    mp_timeout: int
    mp_sleep: float
    mp_max_retries: int
    mp_retry_sleep_sec: float

    # CSV
    csv_sep: str

    # OpenSearch
    opensearch_url: str | None
    opensearch_index: str | None
    opensearch_user: str
    opensearch_pass: str | None

    # Bulk defaults
    bulk_mode: str
    id_field: str

    @staticmethod
    def from_env(project_root: Path) -> Settings:
        """
        Wrapper: conserva el contrato anterior (Settings dataclass),
        pero obtiene la configuración desde el nuevo centro mercadopublico_etl.settings
        + fallback legacy env vars.

        Arquitectura limpia:
        - data_dir: datos de entrada / sample (versionable según tu .gitignore)
        - runtime_dir: TODO estado/outputs (NO versionar): logs, checkpoints, manifests, processed, exports
        """
        # Nuevo centro (fuente de verdad)
        from mercadopublico_etl.settings import get_settings

        core = get_settings()

        src_dir = project_root / "src"

        # Inputs / sample (pueden existir en template)
        data_dir = project_root / "data"

        # Estado / outputs (NO versionar)
        runtime_dir = project_root / "runtime"
        processed_dir = runtime_dir / "processed"
        exports_dir = runtime_dir / "exports"
        logs_dir = runtime_dir / "logs"
        checkpoints_dir = runtime_dir / "checkpoints"
        manifests_dir = runtime_dir / "manifests"

        # Mercado Público (legacy compatible)
        # - Nuevo: MP_API_TICKET
        # - Legacy: MP_API_KEY
        mp_api_key = (
            os.getenv("MP_API_TICKET") or os.getenv("MP_API_KEY") or ""
        ).strip()

        mp_api_base = (
            os.getenv("MP_API_BASE")
            or "https://api.mercadopublico.cl/servicios/v1/publico"
        ).strip()

        # Endpoint final licitaciones (compat con licitaciones_full.py)
        mp_base_url = (os.getenv("MP_BASE_URL") or "").strip()
        if not mp_base_url:
            mp_base_url = f"{mp_api_base.rstrip('/')}/licitaciones.json"

        mp_timeout = int((os.getenv("MP_TIMEOUT") or "30").strip())
        mp_sleep = float((os.getenv("MP_SLEEP") or "0.2").strip())
        mp_max_retries = int((os.getenv("MP_MAX_RETRIES") or "4").strip())
        mp_retry_sleep_sec = float((os.getenv("MP_RETRY_SLEEP_SEC") or "2.0").strip())

        csv_sep = (os.getenv("CSV_SEP") or ",").strip()

        # OpenSearch: preferimos nuevos settings, pero mantenemos compat legacy
        opensearch_url = None
        if getattr(core.opensearch, "hosts", None):
            opensearch_url = (core.opensearch.hosts[0] or "").strip() or None
        if not opensearch_url:
            opensearch_url = (os.getenv("OPENSEARCH_URL") or "").strip() or None

        opensearch_index = (
            getattr(core.contracts, "index_licitaciones_items", "") or ""
        ).strip() or None
        if not opensearch_index:
            opensearch_index = (os.getenv("OPENSEARCH_INDEX") or "").strip() or None

        opensearch_user = (getattr(core.opensearch, "user", "") or "").strip() or (
            os.getenv("OPENSEARCH_USER") or "admin"
        ).strip()

        opensearch_pass = (
            getattr(core.opensearch, "password", "") or ""
        ).strip() or None
        if not opensearch_pass:
            opensearch_pass = (os.getenv("OPENSEARCH_PASS") or "").strip() or None
        if opensearch_pass is None:
            opensearch_pass = (os.getenv("OPENSEARCH_PASSWORD") or "").strip() or None

        bulk_mode = (os.getenv("BULK_MODE") or "upsert").strip()
        id_field = (os.getenv("ID_FIELD") or "ID").strip()

        s = Settings(
            project_root=project_root,
            src_dir=src_dir,
            data_dir=data_dir,
            runtime_dir=runtime_dir,
            processed_dir=processed_dir,
            exports_dir=exports_dir,
            logs_dir=logs_dir,
            checkpoints_dir=checkpoints_dir,
            manifests_dir=manifests_dir,
            mp_api_key=mp_api_key,
            mp_api_base=mp_api_base,
            mp_base_url=mp_base_url,
            mp_timeout=mp_timeout,
            mp_sleep=mp_sleep,
            mp_max_retries=mp_max_retries,
            mp_retry_sleep_sec=mp_retry_sleep_sec,
            csv_sep=csv_sep,
            opensearch_url=opensearch_url,
            opensearch_index=opensearch_index,
            opensearch_user=opensearch_user,
            opensearch_pass=opensearch_pass,
            bulk_mode=bulk_mode,
            id_field=id_field,
        )

        s.require_mp()
        return s

    def require_mp(self) -> None:
        if not self.mp_api_key:
            raise SystemExit(
                "❌ Falta MP_API_TICKET (o legacy MP_API_KEY).\n"
                "Crea/edita tu .env en la raíz del repo y agrega:\n"
                "  MP_API_TICKET=TU_TICKET_REAL\n"
                "  (compat legacy: MP_API_KEY=TU_TICKET_REAL)"
            )

    def require_opensearch(self) -> None:
        missing: list[str] = []
        if not self.opensearch_url:
            missing.append("MP_OS_HOSTS (o legacy OPENSEARCH_URL)")
        if not self.opensearch_index:
            missing.append("MP_INDEX_LICITACIONES_ITEMS (o legacy OPENSEARCH_INDEX)")
        if not self.opensearch_pass:
            missing.append(
                "MP_OS_PASSWORD (o legacy OPENSEARCH_PASS/OPENSEARCH_PASSWORD)"
            )

        if missing:
            raise SystemExit(
                "❌ Config OpenSearch incompleta. Faltan:\n"
                + "\n".join(f"  - {x}" for x in missing)
                + "\n\nDefine estas variables en tu .env (raíz del repo)."
            )


def ensure_dirs() -> None:
    """
    Crea directorios requeridos para ejecución.

    Nota: data_dir se mantiene para inputs/sample.
    Todo lo generado (outputs/estado) vive bajo runtime_dir.
    """
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    settings.processed_dir.mkdir(parents=True, exist_ok=True)
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    settings.checkpoints_dir.mkdir(parents=True, exist_ok=True)
    settings.manifests_dir.mkdir(parents=True, exist_ok=True)


# instancia singleton legacy (compat)
settings = Settings.from_env(PROJECT_ROOT)
