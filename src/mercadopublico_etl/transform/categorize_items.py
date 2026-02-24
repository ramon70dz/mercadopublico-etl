from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd


@dataclass(frozen=True)
class CategorizeConfig:
    """
    Config simple de categorización por keywords.
    Placeholder técnico: luego lo reemplazamos por tu lógica real.
    """

    default_category: str = "SIN_CLASIFICAR"


_KEYWORDS = [
    (
        "COMPUTACION",
        [
            "notebook",
            "laptop",
            "pc",
            "computador",
            "impresora",
            "router",
            "switch",
            "monitor",
            "teclado",
            "mouse",
            "servidor",
            "licencia",
            "software",
        ],
    ),
    (
        "CONSTRUCCION",
        [
            "cemento",
            "hormigon",
            "acero",
            "perfil",
            "plancha",
            "pintura",
            "ladrillo",
            "tuberia",
            "cañeria",
            "mantencion",
            "obra",
            "construccion",
        ],
    ),
    (
        "SALUD",
        [
            "medic",
            "farmac",
            "insumo",
            "jeringa",
            "guante",
            "mascar",
            "clinico",
            "hospital",
            "laboratorio",
            "quirurg",
        ],
    ),
    (
        "ALIMENTOS",
        [
            "alimento",
            "comida",
            "colacion",
            "catering",
            "fruta",
            "verdura",
            "carne",
            "leche",
            "pan",
        ],
    ),
    (
        "TRANSPORTE",
        [
            "bus",
            "vehiculo",
            "camion",
            "pasaje",
            "transporte",
            "flete",
            "logistica",
            "combustible",
            "diesel",
            "bencina",
        ],
    ),
    (
        "SERVICIOS",
        [
            "servicio",
            "asesoria",
            "consultoria",
            "capacitacion",
            "arriendo",
            "mantencion",
            "soporte",
            "desarrollo",
        ],
    ),
    (
        "LIMPIEZA",
        ["aseo", "limpieza", "desinfeccion", "detergente", "jabón", "jabon", "cloro"],
    ),
]

_TEXT_COLUMNS_CANDIDATES = [
    "NombreProducto",
    "Producto",
    "Descripcion",
    "Descripción",
    "Nombre",
    "Glosa",
]


def _pick_text_column(df: pd.DataFrame) -> Optional[str]:
    for c in _TEXT_COLUMNS_CANDIDATES:
        if c in df.columns:
            return c
    return None


def categorize_items_df(
    df_items: pd.DataFrame, cfg: CategorizeConfig | None = None
) -> pd.DataFrame:
    cfg = cfg or CategorizeConfig()
    out = df_items.copy()

    # Asegurar columna Categoria siempre
    if "Categoria" not in out.columns:
        out["Categoria"] = cfg.default_category

    # Si no hay filas, devolvemos igual (no error)
    if len(out) == 0:
        return out

    text_col = _pick_text_column(out)
    if text_col is None:
        # no hay columna textual conocida -> se queda default
        return out

    s = out[text_col].fillna("").astype(str).str.lower()

    # default
    out["Categoria"] = cfg.default_category

    for cat, kws in _KEYWORDS:
        mask = False
        for kw in kws:
            mask = mask | s.str.contains(kw, na=False)
        out.loc[mask, "Categoria"] = cat

    return out


def generate_items_categorizados_csv_from_excel(
    excel_path: Path,
    out_csv_path: Path,
    sep: str = ",",
) -> Path:
    """
    Lee la hoja 'items' desde el Excel FULL y genera CSV categorizado.
    - Si la hoja está vacía, genera un CSV vacío (solo headers) y NO falla.
    """
    if not excel_path.exists():
        raise FileNotFoundError(f"No existe Excel FULL: {excel_path}")

    # read_excel falla si la hoja no existe: eso sí debe ser error (contrato roto)
    df_items = pd.read_excel(excel_path, sheet_name="items")

    # Categorización (maneja vacío)
    df_out = categorize_items_df(df_items)

    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    df_out.to_csv(out_csv_path, index=False, sep=sep)
    return out_csv_path
