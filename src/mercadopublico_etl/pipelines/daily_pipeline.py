from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from mercadopublico_etl.config.settings import ensure_dirs, settings
from mercadopublico_etl.load.opensearch_bulk_load import bulk_load_with_result
from mercadopublico_etl.logging.manifest import DayManifest, write_manifest
from mercadopublico_etl.pipelines.licitaciones_full import run_etl
from mercadopublico_etl.transform.categorize_items import (
    generate_items_categorizados_csv_from_excel,
)
from mercadopublico_etl.validation.data_quality import (
    QualityRules,
    build_quality_report,
    validate_df,
    write_quality_files,
)


@dataclass
class DailyArgs:
    fecha: str
    estado: str = "todos"
    sep: str = settings.csv_sep
    csv: str = ""
    mode: str = settings.bulk_mode
    id_field: str = settings.id_field
    create_id: bool = False
    rebuild: bool = False
    validate: bool = True
    dry_run: bool = False
    bulk_batch_size: int = 1000


def die(msg: str, code: int = 1) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(code)


def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Pipeline diario: ETL licitaciones FULL -> CSV items categorizados -> validación -> OpenSearch bulk load."
    )
    p.add_argument(
        "--fecha", default=str(date.today()), help="YYYY-MM-DD (default: hoy)"
    )
    p.add_argument(
        "--estado", default="todos", help="todos|cerrada|publicada|adjudicada|etc"
    )
    p.add_argument(
        "--sep",
        default=os.getenv("CSV_SEP", ","),
        help="Separador CSV (default ',' o CSV_SEP)",
    )
    p.add_argument(
        "--csv", default="", help="Ruta CSV explícita (override: no genera desde Excel)"
    )
    p.add_argument(
        "--mode", default=os.getenv("BULK_MODE", "upsert"), choices=["index", "upsert"]
    )
    p.add_argument("--id-field", default=os.getenv("ID_FIELD", "ID"))
    p.add_argument(
        "--create-id", action="store_true", help="Crea columna ID si falta (para bulk)"
    )
    p.add_argument(
        "--rebuild",
        action="store_true",
        help="Ignora checkpoint y regenera Excel/CSV desde cero",
    )
    p.add_argument(
        "--no-validate",
        action="store_true",
        help="Desactiva validación y reporte de calidad",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Corre ETL+CSV+validación, pero NO carga a OpenSearch",
    )
    p.add_argument(
        "--bulk-batch-size",
        type=int,
        default=int(os.getenv("BULK_BATCH_SIZE", "1000")),
        help="Tamaño de batch para OpenSearch bulk (default 1000 o BULK_BATCH_SIZE)",
    )
    return p


def _read_csv(csv_path: Path, sep: str) -> pd.DataFrame:
    return pd.read_csv(str(csv_path), sep=sep, encoding="utf-8-sig", engine="python")


def _csv_has_column(csv_path: Path, sep: str, col: str) -> bool:
    df_head = pd.read_csv(
        str(csv_path),
        sep=sep,
        encoding="utf-8-sig",
        engine="python",
        nrows=5,
    )
    return col in df_head.columns


def run_daily(args: DailyArgs) -> None:
    ensure_dirs()

    if args.bulk_batch_size <= 0:
        die("❌ --bulk-batch-size debe ser > 0")

    try:
        fecha_obj = date.fromisoformat(args.fecha)
    except Exception:
        die("❌ Fecha inválida. Usa YYYY-MM-DD (ej 2026-02-22).")

    excel_path = run_etl(fecha_obj, args.estado, rebuild=args.rebuild)
    print(f"\n✅ Excel FULL: {excel_path}")

    # CSV
    if args.csv:
        csv_path = Path(args.csv)
        if not csv_path.exists():
            die(f"❌ CSV no existe: {csv_path}")
        print(f"✅ CSV (override): {csv_path}")
    else:
        fecha_slug = args.fecha.replace("-", "_")
        csv_path = settings.processed_dir / f"items_categorizados_{fecha_slug}.csv"
        try:
            csv_path = generate_items_categorizados_csv_from_excel(
                excel_path=Path(excel_path),
                out_csv_path=csv_path,
                sep=args.sep,
            )
        except Exception as e:
            die(f"❌ No pude generar CSV categorizado desde Excel: {e}")

        print(f"✅ CSV categorizado generado: {csv_path}")

    print(
        f"\n▶ Config: mode={args.mode} | batch={args.bulk_batch_size} | sep='{args.sep}'"
    )

    # Leer CSV
    try:
        df = _read_csv(csv_path, args.sep)
    except Exception as e:
        die(f"❌ No pude leer CSV: {e}")

    csv_rows = int(len(df))
    csv_cols = int(len(df.columns))

    # Calidad
    if args.validate and csv_rows > 0:
        run_id = f"{args.fecha}_{args.estado}_{datetime.now().strftime('%H%M%S')}"
        report = build_quality_report(
            df,
            fecha=args.fecha,
            estado=args.estado,
            csv_path=csv_path,
            rules=QualityRules(),
        )
        json_path, txt_path = write_quality_files(
            report, logs_dir=settings.logs_dir, run_id=run_id
        )
        print(f"🧾 Calidad: {json_path}")
        print(f"🧾 Calidad (txt): {txt_path}")

        ok, problems = validate_df(df, rules=QualityRules())
        if not ok:
            die("❌ Validación de datos falló:\n- " + "\n- ".join(problems))

    # Determinar si hay ID y si se creará
    force_create_id = args.create_id
    if csv_rows > 0:
        try:
            if not _csv_has_column(csv_path, args.sep, args.id_field):
                print(
                    f"ℹ️ CSV no trae '{args.id_field}'. Se creará automáticamente en el bulk."
                )
                force_create_id = True
        except Exception as e:
            die(f"❌ No pude inspeccionar columnas del CSV: {e}")

    # Manifiesto base
    manifest = DayManifest(
        timestamp=datetime.now().isoformat(timespec="seconds"),
        fecha=args.fecha,
        estado=args.estado,
        rebuild=args.rebuild,
        dry_run=args.dry_run,
        validate=args.validate,
        excel_path=str(excel_path),
        csv_path=str(csv_path),
        csv_rows=csv_rows,
        csv_cols=csv_cols,
        bulk_mode=args.mode,
        bulk_batch_size=args.bulk_batch_size,
        id_field=args.id_field,
        create_id=bool(force_create_id),
        opensearch_url=str(settings.opensearch_url or ""),
        opensearch_index=str(settings.opensearch_index or ""),
        bulk_executed=False,
        bulk_ok=None,
        bulk_err=None,
        bulk_message=None,
    )

    # 0 filas: no bulk
    if csv_rows == 0:
        manifest.bulk_executed = False
        manifest.bulk_message = "CSV vacío (0 filas)"
        out = write_manifest(manifest, settings.logs_dir / "manifests")
        print(f"🧾 Manifest: {out}")
        print("✅ Pipeline OK (sin carga, 0 items)")
        return

    # Dry-run: no bulk
    if args.dry_run:
        manifest.bulk_executed = False
        manifest.bulk_message = "DRY-RUN"
        out = write_manifest(manifest, settings.logs_dir / "manifests")
        print(f"🧾 Manifest: {out}")
        print("🧪 DRY-RUN: no se ejecuta carga a OpenSearch.")
        print("✅ Pipeline OK (dry-run)")
        return

    # ✅ Fail fast: OpenSearch requerido si vamos a ejecutar bulk real
    settings.require_opensearch()

    # Bulk
    code, ok_total, err_total, msg = bulk_load_with_result(
        input_path=csv_path,
        sep=args.sep,
        mode=args.mode,
        id_field=args.id_field,
        create_id=force_create_id,
        batch_size=args.bulk_batch_size,
    )

    manifest.bulk_executed = True
    manifest.bulk_ok = int(ok_total)
    manifest.bulk_err = int(err_total)
    manifest.bulk_message = str(msg)

    out = write_manifest(manifest, settings.logs_dir / "manifests")
    print(f"🧾 Manifest: {out}")

    if code != 0:
        raise SystemExit(int(code))

    print("✅ Pipeline OK")


def main() -> int:
    ns = build_argparser().parse_args()
    run_daily(
        DailyArgs(
            fecha=ns.fecha,
            estado=ns.estado,
            sep=ns.sep,
            csv=ns.csv,
            mode=ns.mode,
            id_field=ns.id_field,
            create_id=ns.create_id,
            rebuild=ns.rebuild,
            validate=(not ns.no_validate),
            dry_run=ns.dry_run,
            bulk_batch_size=ns.bulk_batch_size,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
