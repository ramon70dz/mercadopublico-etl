# src/transform.py
import pandas as pd


def _to_list(x):
    if x is None:
        return []
    if isinstance(x, list):
        return x
    return [x]


def extraer_licitaciones(payload: dict) -> list:
    """
    Devuelve una lista de licitaciones desde distintas formas de respuesta:
    - {"Listado": {"Licitacion": [ ... ]}}
    - {"Listado": [ ... ]}
    - {"Listado": {"Licitacion": {...}}}
    """
    listado = payload.get("Listado")

    if isinstance(listado, dict):
        return _to_list(listado.get("Licitacion"))
    if isinstance(listado, list):
        return listado
    return []


def normalize_full(licitaciones: list, max_level: int = 10) -> pd.DataFrame:
    """
    Normaliza 'todo lo posible' a columnas (aplana JSON).
    max_level alto para capturar mayor profundidad.
    """
    if not licitaciones:
        return pd.DataFrame()
    return pd.json_normalize(licitaciones, max_level=max_level)
