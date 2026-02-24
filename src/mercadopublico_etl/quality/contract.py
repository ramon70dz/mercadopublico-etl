from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ContractResult:
    ok: bool
    errors: list[str]
    stats: dict[str, Any]


def _nonnull_ratio(series: pd.Series) -> float:
    if len(series) == 0:
        return 0.0
    return float(series.notna().mean())


def validate_items_csv_contract(df: pd.DataFrame) -> ContractResult:
    """
    Contrato mínimo para items categorizados (según tu CSV real):
      ['Correlativo', 'CodigoProducto', 'CodigoCategoria', 'Categoria',
       'NombreProducto', 'Descripcion', 'UnidadMedida', 'Cantidad',
       'Adjudicacion', 'CodigoExterno']

    Reglas fuertes:
    - Columnas requeridas: CodigoExterno, Correlativo, NombreProducto, Cantidad
    - CodigoExterno: no vacío
    - Correlativo: no vacío
    - NombreProducto: no vacío
    - Cantidad: numérica y > 0 (cuando sea posible)
    """
    errors: list[str] = []
    stats: dict[str, Any] = {
        "rows": int(len(df)),
        "cols": int(len(df.columns)),
        "columns": list(df.columns),
    }

    required = ["CodigoExterno", "Correlativo", "NombreProducto", "Cantidad"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        errors.append(f"Faltan columnas requeridas: {missing}")
        return ContractResult(ok=False, errors=errors, stats=stats)

    # No vacíos (trim para strings)
    codigo = df["CodigoExterno"]
    correl = df["Correlativo"]
    nombre = df["NombreProducto"]

    codigo_str = codigo.astype(str).str.strip()
    codigo_bad = (
        (codigo.isna()) | (codigo_str == "") | (codigo_str.str.lower() == "nan")
    )
    stats["CodigoExterno_nonnull_ratio"] = _nonnull_ratio(codigo)
    if int(codigo_bad.sum()) > 0:
        errors.append(
            f"CodigoExterno: {int(codigo_bad.sum())} fila(s) vacía(s) / inválida(s)"
        )

    correl_str = correl.astype(str).str.strip()
    correl_bad = (
        (correl.isna()) | (correl_str == "") | (correl_str.str.lower() == "nan")
    )
    stats["Correlativo_nonnull_ratio"] = _nonnull_ratio(correl)
    if int(correl_bad.sum()) > 0:
        errors.append(
            f"Correlativo: {int(correl_bad.sum())} fila(s) vacía(s) / inválida(s)"
        )

    nombre_str = nombre.astype(str).str.strip()
    nombre_bad = (
        (nombre.isna()) | (nombre_str == "") | (nombre_str.str.lower() == "nan")
    )
    stats["NombreProducto_nonnull_ratio"] = _nonnull_ratio(nombre)
    if int(nombre_bad.sum()) > 0:
        errors.append(
            f"NombreProducto: {int(nombre_bad.sum())} fila(s) vacía(s) / inválida(s)"
        )

    # Cantidad numérica y > 0
    cant_raw = df["Cantidad"]
    cant_num = pd.to_numeric(cant_raw, errors="coerce")
    cant_bad_nan = cant_num.isna()
    cant_bad_le0 = (cant_num <= 0) & (~cant_bad_nan)

    stats["Cantidad_nonnull_ratio"] = _nonnull_ratio(cant_raw)
    stats["Cantidad_numeric_ratio"] = (
        float((~cant_bad_nan).mean()) if len(df) > 0 else 0.0
    )

    if int(cant_bad_nan.sum()) > 0:
        errors.append(
            f"Cantidad: {int(cant_bad_nan.sum())} fila(s) no numérica(s) / inválida(s)"
        )
    if int(cant_bad_le0.sum()) > 0:
        errors.append(f"Cantidad: {int(cant_bad_le0.sum())} fila(s) con valor <= 0")

    return ContractResult(ok=(len(errors) == 0), errors=errors, stats=stats)
