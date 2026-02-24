from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd


@dataclass(frozen=True)
class QualityRules:
    required_columns: Tuple[str, ...] = (
        "CodigoExterno",
        "Correlativo",
        "NombreProducto",
        "Cantidad",
        "Categoria",
    )
    key_columns_no_null: Tuple[str, ...] = ("CodigoExterno", "Correlativo")
    numeric_columns: Tuple[str, ...] = ("Cantidad",)


def _safe_int(x: Any) -> int:
    try:
        return int(x)
    except Exception:
        return 0


def build_quality_report(
    df: pd.DataFrame,
    *,
    fecha: str,
    estado: str,
    csv_path: Path,
    rules: QualityRules | None = None,
) -> Dict[str, Any]:
    rules = rules or QualityRules()

    report: Dict[str, Any] = {}
    report["timestamp"] = datetime.now().isoformat(timespec="seconds")
    report["fecha"] = fecha
    report["estado"] = estado
    report["csv_path"] = str(csv_path)
    report["rows"] = int(len(df))
    report["cols"] = int(len(df.columns))
    report["columns"] = list(map(str, df.columns.tolist()))

    # Nulls por columna (top 30)
    nulls = df.isna().sum().sort_values(ascending=False)
    report["nulls_top"] = {k: _safe_int(v) for k, v in nulls.head(30).items()}

    # Categorías top
    if "Categoria" in df.columns and len(df) > 0:
        vc = df["Categoria"].fillna("NULL").astype(str).value_counts().head(20)
        report["categoria_top"] = {k: _safe_int(v) for k, v in vc.items()}
    else:
        report["categoria_top"] = {}

    # Checks
    missing_required = [c for c in rules.required_columns if c not in df.columns]
    report["missing_required_columns"] = missing_required

    key_nulls: Dict[str, int] = {}
    for c in rules.key_columns_no_null:
        if c in df.columns:
            key_nulls[c] = _safe_int(df[c].isna().sum())
    report["key_nulls"] = key_nulls

    numeric_issues: Dict[str, int] = {}
    for c in rules.numeric_columns:
        if c in df.columns:
            s = pd.to_numeric(df[c], errors="coerce")
            numeric_issues[c] = _safe_int(s.isna().sum())
    report["numeric_parse_nulls"] = numeric_issues

    return report


def validate_df(
    df: pd.DataFrame,
    *,
    rules: QualityRules | None = None,
) -> Tuple[bool, List[str]]:
    rules = rules or QualityRules()
    problems: List[str] = []

    # 1) columnas requeridas
    missing = [c for c in rules.required_columns if c not in df.columns]
    if missing:
        problems.append(f"Faltan columnas requeridas: {missing}")

    # 2) claves no nulas
    for c in rules.key_columns_no_null:
        if c in df.columns:
            n = int(df[c].isna().sum())
            if n > 0:
                problems.append(f"Columna clave '{c}' tiene {n} nulos.")

    # 3) numéricos parseables
    for c in rules.numeric_columns:
        if c in df.columns:
            s = pd.to_numeric(df[c], errors="coerce")
            n = int(s.isna().sum())
            if n > 0:
                problems.append(
                    f"Columna numérica '{c}' tiene {n} valores no numéricos/NaN."
                )

    ok = len(problems) == 0
    return ok, problems


def write_quality_files(
    report: Dict[str, Any],
    *,
    logs_dir: Path,
    run_id: str,
) -> Tuple[Path, Path]:
    logs_dir.mkdir(parents=True, exist_ok=True)

    json_path = logs_dir / f"quality_{run_id}.json"
    txt_path = logs_dir / f"quality_{run_id}.txt"

    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines: List[str] = []
    lines.append(f"timestamp: {report.get('timestamp')}")
    lines.append(f"fecha: {report.get('fecha')} | estado: {report.get('estado')}")
    lines.append(f"csv: {report.get('csv_path')}")
    lines.append(f"rows: {report.get('rows')} | cols: {report.get('cols')}")
    lines.append("")
    lines.append("missing_required_columns:")
    lines.append(str(report.get("missing_required_columns", [])))
    lines.append("")
    lines.append("key_nulls:")
    lines.append(str(report.get("key_nulls", {})))
    lines.append("")
    lines.append("numeric_parse_nulls:")
    lines.append(str(report.get("numeric_parse_nulls", {})))
    lines.append("")
    lines.append("categoria_top:")
    lines.append(str(report.get("categoria_top", {})))
    lines.append("")
    lines.append("nulls_top:")
    lines.append(str(report.get("nulls_top", {})))

    txt_path.write_text("\n".join(lines), encoding="utf-8")

    return json_path, txt_path
