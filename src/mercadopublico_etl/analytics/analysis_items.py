import datetime as dt
from pathlib import Path

import pandas as pd


def pick_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def clean_text(s: pd.Series):
    return s.astype(str).str.replace(r"\s+", " ", regex=True).str.strip()


def main():
    # Usa el Excel más reciente generado por el ETL
    xlsx = sorted(Path(".").glob("licitaciones_full_*.xlsx"))[-1]
    df = pd.read_excel(xlsx, sheet_name="items")

    print(f"✅ Archivo: {xlsx.name}")
    print(f"✅ Hoja items: filas={len(df)} cols={len(df.columns)}")

    # Columnas del ETL (seguras)
    col_codigo = pick_col(df, ["CodigoExterno"])
    col_estado = pick_col(df, ["Estado"])
    col_org = pick_col(df, ["Comprador.NombreOrganismo"])
    col_region = pick_col(df, ["Comprador.RegionUnidad"])

    # Columnas de item (pueden variar)
    col_desc = pick_col(
        df, ["Item.Descripcion", "Item.NombreProducto", "Item.Producto"]
    )
    col_prod = pick_col(
        df, ["Item.CodigoProducto", "Item.Codigo", "Item.CodigoProductoChileCompra"]
    )
    col_qty = pick_col(df, ["Item.Cantidad"])
    col_um = pick_col(df, ["Item.UnidadMedida", "Item.Unidad"])
    col_monto = pick_col(
        df,
        [
            "Item.Monto",
            "Item.PrecioUnitario",
            "Item.ValorUnitario",
            "Item.MontoEstimado",
        ],
    )

    print("\n🔎 Columnas detectadas:")
    print("  codigo:", col_codigo)
    print("  estado:", col_estado)
    print("  org   :", col_org)
    print("  region:", col_region)
    print("  desc  :", col_desc)
    print("  prod  :", col_prod)
    print("  qty   :", col_qty)
    print("  um    :", col_um)
    print("  monto :", col_monto)

    # Limpieza
    if col_desc:
        df[col_desc] = clean_text(df[col_desc])

    if col_qty and col_qty in df.columns:
        df[col_qty] = pd.to_numeric(df[col_qty], errors="coerce")

    if col_monto and col_monto in df.columns:
        df[col_monto] = pd.to_numeric(df[col_monto], errors="coerce")

    # Elegimos clave para agrupar "qué se compra"
    group_key = col_prod or col_desc
    if not group_key:
        raise ValueError(
            "No encontré una columna para identificar el item (producto o descripción)."
        )

    # === Top por frecuencia (cuántas veces aparece el item) ===
    top_count = (
        df.groupby(group_key)
        .size()
        .sort_values(ascending=False)
        .head(50)
        .reset_index(name="ItemsCount")
    )

    # === Top por cantidad total (si existe) ===
    top_qty = pd.DataFrame()
    if col_qty:
        top_qty = (
            df.groupby(group_key)[col_qty]
            .sum(min_count=1)
            .sort_values(ascending=False)
            .head(50)
            .reset_index(name="QtyTotal")
        )

    # === Top por monto total (si existe) ===
    top_monto = pd.DataFrame()
    if col_monto:
        top_monto = (
            df.groupby(group_key)[col_monto]
            .sum(min_count=1)
            .sort_values(ascending=False)
            .head(50)
            .reset_index(name="MontoTotal")
        )

    # === Qué se compra por región (top 15 items por región) ===
    top_items_region = pd.DataFrame()
    if col_region:
        # contamos items por región y producto
        tmp = (
            df.groupby([col_region, group_key])
            .size()
            .reset_index(name="ItemsCount")
            .sort_values([col_region, "ItemsCount"], ascending=[True, False])
        )
        # top 15 por región
        top_items_region = tmp.groupby(col_region).head(15)

    # === Qué se compra por organismo (top 15 items por organismo) ===
    top_items_org = pd.DataFrame()
    if col_org:
        tmp = (
            df.groupby([col_org, group_key])
            .size()
            .reset_index(name="ItemsCount")
            .sort_values([col_org, "ItemsCount"], ascending=[True, False])
        )
        top_items_org = tmp.groupby(col_org).head(15)

    # === Resumen por región y por organismo ===
    resumen_region = pd.DataFrame()
    if col_region:
        agg = {"ItemsCount": (group_key, "count")}
        if col_monto:
            agg["MontoTotal"] = (col_monto, "sum")
        resumen_region = (
            df.groupby(col_region)
            .agg(**agg)
            .reset_index()
            .sort_values("ItemsCount", ascending=False)
        )

    resumen_org = pd.DataFrame()
    if col_org:
        agg = {"ItemsCount": (group_key, "count")}
        if col_monto:
            agg["MontoTotal"] = (col_monto, "sum")
        resumen_org = (
            df.groupby(col_org)
            .agg(**agg)
            .reset_index()
            .sort_values("ItemsCount", ascending=False)
            .head(50)
        )

    # Consola (preview)
    print("\n📌 Top 15 'qué se compra' (por frecuencia)")
    print(top_count.head(15).to_string(index=False))

    if not top_qty.empty:
        print("\n📌 Top 15 'qué se compra' (por cantidad total)")
        print(top_qty.head(15).to_string(index=False))

    if not top_monto.empty:
        print("\n📌 Top 15 'qué se compra' (por monto total)")
        print(top_monto.head(15).to_string(index=False))

    # Exportar Excel de reporte
    out = f"reporte_items_{dt.date.today().isoformat()}.xlsx"
    with pd.ExcelWriter(out, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="items_raw")
        top_count.to_excel(w, index=False, sheet_name="top_items_count")
        if not top_qty.empty:
            top_qty.to_excel(w, index=False, sheet_name="top_items_qty")
        if not top_monto.empty:
            top_monto.to_excel(w, index=False, sheet_name="top_items_monto")
        if not resumen_region.empty:
            resumen_region.to_excel(w, index=False, sheet_name="resumen_region")
        if not resumen_org.empty:
            resumen_org.to_excel(w, index=False, sheet_name="resumen_org")
        if not top_items_region.empty:
            top_items_region.to_excel(w, index=False, sheet_name="top_items_region")
        if not top_items_org.empty:
            top_items_org.to_excel(w, index=False, sheet_name="top_items_org")

    print(f"\n✅ Reporte exportado: {out}")


if __name__ == "__main__":
    main()
