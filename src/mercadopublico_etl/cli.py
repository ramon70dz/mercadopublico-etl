from __future__ import annotations

import argparse
import sys

from mercadopublico_etl.pipelines.daily_pipeline import run_daily, DailyArgs
from mercadopublico_etl.pipelines.run_range import run_range, RangeArgs


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mercadopublico_etl", description="Mercado Público ETL CLI"
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # -----------------------
    # run (1 día)
    # -----------------------
    runp = sub.add_parser(
        "run", help="Ejecuta pipeline diario (ETL + CSV + validación + OpenSearch)"
    )
    runp.add_argument("--fecha", required=True, help="YYYY-MM-DD")
    runp.add_argument(
        "--estado", default="todos", help="Estado API (todos|cerrada|publicada|etc)"
    )
    runp.add_argument(
        "--mode",
        default="upsert",
        choices=["index", "upsert"],
        help="Modo bulk (default upsert)",
    )
    runp.add_argument("--sep", default=",", help="Separador CSV (default ',')")
    runp.add_argument(
        "--csv", default="", help="CSV explícito (override: no genera desde Excel)"
    )
    runp.add_argument("--id-field", default="ID", help="Campo ID (default ID)")
    runp.add_argument(
        "--create-id",
        action="store_true",
        help="Crear ID si falta (normalmente no necesario)",
    )
    runp.add_argument(
        "--rebuild",
        action="store_true",
        help="Ignora checkpoint y regenera Excel/CSV desde cero",
    )
    runp.add_argument(
        "--dry-run",
        action="store_true",
        help="Corre ETL+CSV(+validación opcional), pero NO carga a OpenSearch",
    )
    runp.add_argument(
        "--bulk-batch-size",
        type=int,
        default=1000,
        help="Tamaño batch OpenSearch bulk (default 1000; también puedes usar BULK_BATCH_SIZE en .env)",
    )
    runp.add_argument(
        "--no-validate",
        action="store_true",
        help="Desactiva validación y reportes de calidad",
    )

    # -----------------------
    # run-range (rango)
    # -----------------------
    rangep = sub.add_parser(
        "run-range", help="Ejecuta pipeline por rango de fechas (inclusive)"
    )
    rangep.add_argument(
        "--from", dest="date_from", required=True, help="YYYY-MM-DD (inicio)"
    )
    rangep.add_argument(
        "--to", dest="date_to", required=True, help="YYYY-MM-DD (fin, inclusive)"
    )
    rangep.add_argument(
        "--estado", default="todos", help="Estado API (todos|cerrada|publicada|etc)"
    )
    rangep.add_argument(
        "--mode",
        default="upsert",
        choices=["index", "upsert"],
        help="Modo bulk (default upsert)",
    )
    rangep.add_argument("--sep", default=",", help="Separador CSV (default ',')")
    rangep.add_argument("--id-field", default="ID", help="Campo ID (default ID)")
    rangep.add_argument(
        "--bulk-batch-size",
        type=int,
        default=1000,
        help="Tamaño batch OpenSearch bulk (default 1000; también puedes usar BULK_BATCH_SIZE en .env)",
    )
    rangep.add_argument(
        "--rebuild", action="store_true", help="Rebuild en cada día (ignora checkpoint)"
    )
    rangep.add_argument(
        "--dry-run",
        action="store_true",
        help="No carga OpenSearch (solo ETL+CSV+validación opcional)",
    )
    rangep.add_argument(
        "--no-validate",
        action="store_true",
        help="Desactiva validación y reportes de calidad",
    )

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "run":
        run_daily(
            DailyArgs(
                fecha=args.fecha,
                estado=args.estado,
                sep=args.sep,
                csv=args.csv,
                mode=args.mode,
                id_field=args.id_field,
                create_id=args.create_id,
                rebuild=args.rebuild,
                dry_run=args.dry_run,
                bulk_batch_size=args.bulk_batch_size,
                validate=(not args.no_validate),
            )
        )
        return 0

    if args.cmd == "run-range":
        code = run_range(
            RangeArgs(
                date_from=args.date_from,
                date_to=args.date_to,
                estado=args.estado,
                sep=args.sep,
                mode=args.mode,
                id_field=args.id_field,
                bulk_batch_size=args.bulk_batch_size,
                dry_run=args.dry_run,
                rebuild=args.rebuild,
                validate=(not args.no_validate),
            )
        )
        return int(code)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
