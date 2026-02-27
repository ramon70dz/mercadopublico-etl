from __future__ import annotations

"""
DEPRECATION NOTICE (internal):
- Este módulo se mantiene por compatibilidad temporal.
- La configuración oficial vive en: mercadopublico_etl.settings
- El wrapper legacy principal vive en: mercadopublico_etl.config.settings
"""

from mercadopublico_etl.config.settings import (  # noqa: F401,E402
    PROJECT_ROOT,
    Settings,
    ensure_dirs,
    settings,
)
