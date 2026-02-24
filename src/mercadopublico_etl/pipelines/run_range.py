from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import List, Tuple

from mercadopublico_etl.config.settings import settings
from mercadopublico_etl.pipelines.daily_pipeline import DailyArgs, run_daily


@dataclass(frozen=True)
class RangeArgs:
    date_from: str
    date_to: str
    estado: str = "todos"
    sep: str = ","
    mode: str = "upsert"
    id_field: str = "ID"
    bulk_batch_size: int = 1000
    dry_run: bool = False
    rebuild: bool = False
    validate: bool = True


def _parse_iso(d: str) -> date:
    return date.fromisoformat(d)


def _daterange(d1: date, d2: date) -> List[date]:
    if d2 < d1:
        raise ValueError("date_to debe ser >= date_from")
    days: List[date] = []
    cur = d1
    while cur <= d2:
        days.append(cur)
        cur = cur + timedelta(days=1)
    return days


def _latest_manifest_for(fecha: str, estado: str) -> Path | None:
    d = settings.logs_dir / "manifests"
    if not d.exists():
        return None
    candidates = list(d.glob(f"manifest_{fecha}_{estado}_*.json"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _manifest_csv_rows(p: Path) -> int:
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
        return int(j.get("csv_rows", 0))
    except Exception:
        return 0


def run_range(args: RangeArgs) -> int:
    d1 = _parse_iso(args.date_from)
    d2 = _parse_iso(args.date_to)
    days = _daterange(d1, d2)

    print(f"▶ RUN-RANGE: {args.date_from} → {args.date_to} | días={len(days)}")
    print(
        f"▶ Config: estado={args.estado} | mode={args.mode} | batch={args.bulk_batch_size} | "
        f"dry_run={args.dry_run} | rebuild={args.rebuild} | validate={args.validate}"
    )

    ok_with_items: List[str] = []
    ok_empty: List[str] = []
    fail_days: List[Tuple[str, str]] = []

    for day in days:
        fecha = day.isoformat()
        print("\n" + "=" * 70)
        print(f"▶ Día: {fecha} | estado={args.estado}")
        print("=" * 70)

        try:
            run_daily(
                DailyArgs(
                    fecha=fecha,
                    estado=args.estado,
                    sep=args.sep,
                    csv="",
                    mode=args.mode,
                    id_field=args.id_field,
                    create_id=False,
                    rebuild=args.rebuild,
                    validate=args.validate,
                    dry_run=args.dry_run,
                    bulk_batch_size=args.bulk_batch_size,
                )
            )

            mp = _latest_manifest_for(fecha, args.estado)
            rows = _manifest_csv_rows(mp) if mp else 0
            if rows > 0:
                ok_with_items.append(fecha)
            else:
                ok_empty.append(fecha)

        except SystemExit as e:
            code = int(getattr(e, "code", 1) or 1)
            if code == 0:
                ok_with_items.append(fecha)
            else:
                fail_days.append((fecha, f"SystemExit({code})"))
        except Exception as e:
            fail_days.append((fecha, f"{type(e).__name__}: {e}"))

    print("\n" + "=" * 70)
    print("✅ RESUMEN RUN-RANGE")
    print("=" * 70)
    print(f"OK con items: {len(ok_with_items)} día(s)")
    if ok_with_items:
        print("  - " + ", ".join(ok_with_items))

    print(f"OK sin items: {len(ok_empty)} día(s)")
    if ok_empty:
        print("  - " + ", ".join(ok_empty))

    if fail_days:
        print(f"FAIL: {len(fail_days)} día(s)")
        for d, reason in fail_days:
            print(f"  - {d}: {reason}")
        return 2

    print("✅ RUN-RANGE terminado OK (sin fallos)")
    return 0
