# src/analysis.py
import datetime as dt
from pathlib import Path

import pandas as pd

# === AJUSTA ESTO SI TU ARCHIVO TIENE OTRO NOMBRE ===
XLSX_INPUT = "licitaciones_full_2026-02-03.xlsx"
SHEET_NAME = "detalle_full"


def pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Devuelve la primera columna existente de una lista de candidatos."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


def normalize_text_series(s: pd.Series) -> pd.Series:
    return s.astype(str).str.replace(r"\s+", " ", regex=True).str.strip()


def main():
    xlsx_path = Path(XLSX_INPUT)
    if not xlsx_path.exists():
        raise FileNotFoundError(
            f"No encuentro el archivo '{XLSX_INPUT}' en {Path.cwd()}\n"
            "Tip: ejecuta este script desde la raíz del proyecto (mercadopublico-etl) "
            "y/o ajusta XLSX_INPUT al nombre real."
        )

    # 1) Cargar Excel (detalle_full)
    df = pd.read_excel(xlsx_path, sheet_name=SHEET_NAME)
    print(f"✅ Cargado: {xlsx_path.name}")
    print(f"   Filas: {len(df)} | Columnas: {len(df.columns)}")

    # 2) Detectar columnas clave
    col_codigo = pick_col(df, ["CodigoExterno"])
    col_nombre = pick_col(df, ["Nombre"])
    col_estado = pick_col(df, ["Estado"])
    col_monto = pick_col(
        df, ["MontoEstimado", "Montos.MontoEstimado", "MontoEstimado.Value"]
    )
    col_org = pick_col(df, ["Comprador.NombreOrganismo", "Comprador.Nombre"])
    col_region = pick_col(df, ["Comprador.RegionUnidad", "Comprador.Region"])
    col_pub = pick_col(df, ["Fechas.FechaPublicacion"])
    col_cierre = pick_col(df, ["Fechas.FechaCierre"])

    print("\n🔎 Columnas detectadas:")
    print("  código:", col_codigo)
    print("  nombre:", col_nombre)
    print("  estado:", col_estado)
    print("  monto :", col_monto)
    print("  org   :", col_org)
    print("  región:", col_region)
    print("  pub   :", col_pub)
    print("  cierre:", col_cierre)

    # 3) Limpieza básica (tipos)
    if col_monto:
        df[col_monto] = pd.to_numeric(df[col_monto], errors="coerce")

    for c in [col_pub, col_cierre]:
        if c:
            df[c] = pd.to_datetime(df[c], errors="coerce")

    if col_nombre:
        df[col_nombre] = normalize_text_series(df[col_nombre])

    # 4) Métricas generales
    print("\n📌 Resumen general")
    if col_codigo:
        print("  Licitaciones únicas:", df[col_codigo].nunique())
    else:
        print("  Licitaciones (filas):", len(df))

    if col_monto:
        total_monto = df[col_monto].sum(skipna=True)
        prom_monto = df[col_monto].mean(skipna=True)
        print("  Monto total (suma):", total_monto)
        print("  Monto promedio     :", prom_monto)

    # 5) Abiertas vs cerradas (definición práctica)
    # Ajustable: aquí consideramos "Publicada" como abierta. El resto cerrada.
    if col_estado:
        abiertos = {"Publicada"}
        df["AbiertaCerrada"] = df[col_estado].apply(
            lambda x: "Abierta" if x in abiertos else "Cerrada"
        )

    # 6) Tablas resumen
    t_estado = pd.DataFrame()
    if col_estado:
        t_estado = (
            df[col_estado]
            .value_counts(dropna=False)
            .rename_axis("Estado")
            .reset_index(name="Cantidad")
        )

    t_ab = pd.DataFrame()
    if "AbiertaCerrada" in df.columns:
        t_ab = (
            df["AbiertaCerrada"]
            .value_counts(dropna=False)
            .rename_axis("AbiertaCerrada")
            .reset_index(name="Cantidad")
        )

    t_region = pd.DataFrame()
    if col_region:
        # Si hay código externo, usamos nunique para evitar duplicados raros
        key_for_count = (col_codigo, "nunique") if col_codigo else ("Nombre", "count")
        agg = {"Cantidad": key_for_count}
        if col_monto:
            agg["MontoTotal"] = (col_monto, "sum")
            agg["MontoPromedio"] = (col_monto, "mean")

        t_region = (
            df.groupby(col_region)
            .agg(**agg)
            .reset_index()
            .sort_values("Cantidad", ascending=False)
        )

    t_org = pd.DataFrame()
    if col_org:
        key_for_count = (col_codigo, "nunique") if col_codigo else ("Nombre", "count")
        agg = {"Cantidad": key_for_count}
        if col_monto:
            agg["MontoTotal"] = (col_monto, "sum")
            agg["MontoPromedio"] = (col_monto, "mean")

        t_org = (
            df.groupby(col_org)
            .agg(**agg)
            .reset_index()
            .sort_values("Cantidad", ascending=False)
            .head(30)
        )

    # 7) Imprimir resúmenes principales en consola
    if not t_ab.empty:
        print("\n📌 Abiertas vs cerradas")
        print(t_ab.to_string(index=False))

    if not t_estado.empty:
        print("\n📌 Conteo por estado (top 20)")
        print(t_estado.head(20).to_string(index=False))

    if not t_org.empty:
        print("\n📌 Top 15 organismos por cantidad")
        print(t_org.head(15)[[col_org, "Cantidad"]].to_string(index=False))

    if col_monto and not t_org.empty:
        print("\n📌 Top 15 organismos por monto total (estimado)")
        t_org_m = (
            t_org[[col_org, "MontoTotal"]]
            .sort_values("MontoTotal", ascending=False)
            .head(15)
        )
        print(t_org_m.to_string(index=False))

    if not t_region.empty:
        print("\n📌 Conteo por región (top 30)")
        cols_show = [col_region, "Cantidad"]
        print(t_region[cols_show].head(30).to_string(index=False))

        if col_monto:
            print("\n📌 Monto total estimado por región (top 30)")
            print(
                t_region[[col_region, "MontoTotal"]]
                .sort_values("MontoTotal", ascending=False)
                .head(30)
                .to_string(index=False)
            )

    # 8) Próximos cierres (limpio)
    if col_cierre and col_nombre:
        print("\n📌 Próximos cierres (top 20)")
        tmp = (
            df[[col_cierre, col_nombre]]
            .dropna(subset=[col_cierre])
            .sort_values(col_cierre)
            .head(20)
            .copy()
        )
        tmp[col_nombre] = normalize_text_series(tmp[col_nombre])
        print(tmp.to_string(index=False))

    # 9) Exportar reporte a Excel (multi-hoja)
    # Fecha en nombre del reporte:
    # si existe col_pub, intentamos usar el día;
    # si no, usamos hoy.
    report_date = dt.date.today().isoformat()
    report_out = f"reporte_licitaciones_{report_date}.xlsx"

    with pd.ExcelWriter(report_out, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="data_full")
        if not t_ab.empty:
            t_ab.to_excel(w, index=False, sheet_name="abiertas_vs_cerradas")
        if not t_estado.empty:
            t_estado.to_excel(w, index=False, sheet_name="por_estado")
        if not t_region.empty:
            t_region.to_excel(w, index=False, sheet_name="por_region")
        if not t_org.empty:
            t_org.to_excel(w, index=False, sheet_name="top_organismos")

    print(f"\n✅ Reporte exportado: {report_out}")
    print(
        "   Hojas: data_full, abiertas_vs_cerradas, por_estado, por_region,"
        " top_organismos"
    )


if __name__ == "__main__":
    main()
