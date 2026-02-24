from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth

from mercadopublico_etl.quality.contract import validate_items_csv_contract

DEFAULT_BATCH_SIZE = 1000


@dataclass
class OSConfig:
    url: str
    index: str
    user: str
    password: str
    verify_ssl: bool = False
    timeout: int = 30


def eprint(*args: object) -> None:
    print(*args, file=sys.stderr)


def die(msg: str, code: int = 1) -> None:
    eprint(msg)
    raise SystemExit(code)


def dataframe_from_csv(path: str, sep: str) -> pd.DataFrame:
    return pd.read_csv(
        path,
        sep=sep,
        encoding="utf-8-sig",
        engine="python",
        on_bad_lines="warn",
    )


def normalize_col(s: str) -> str:
    return (
        s.strip()
        .replace("\ufeff", "")
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
        .lower()
    )


def find_column(df: pd.DataFrame, candidates: Iterable[str]) -> Optional[str]:
    cols = list(df.columns)
    norm_map = {normalize_col(c): c for c in cols}

    for cand in candidates:
        if cand in cols:
            return cand
        key = normalize_col(cand)
        if key in norm_map:
            return norm_map[key]
    return None


def ensure_id_column(
    df: pd.DataFrame,
    id_field: str,
    create_id: bool,
    id_from: Optional[list[str]] = None,
) -> pd.DataFrame:
    if id_field in df.columns:
        return df

    if not create_id:
        die(
            f"ERROR: No existe columna '{id_field}'.\n"
            "Opciones:\n"
            f"  - Re-exporta el CSV incluyendo '{id_field}'\n"
            "  - O ejecuta con --create-id para crearla desde columnas existentes"
        )

    # columnas explícitas
    if id_from and len(id_from) == 2:
        col_a = find_column(df, [id_from[0]])
        col_b = find_column(df, [id_from[1]])
        missing: list[str] = []
        if not col_a:
            missing.append(id_from[0])
        if not col_b:
            missing.append(id_from[1])
        if missing:
            die(
                "ERROR: No puedo construir ID único. Faltan columnas: "
                + ", ".join(missing)
                + f"\nColumnas detectadas ({len(df.columns)}): {list(df.columns)[:40]}{' ...' if len(df.columns) > 40 else ''}"
            )
    else:
        # auto-detect para tu caso real
        col_a = find_column(df, ["CodigoExterno", "CódigoExterno", "codigo_externo"])
        col_b = find_column(
            df,
            [
                "Correlativo",  # tu CSV real
                "ItemCorrelativo",
                "Item Correlativo",
                "Item_Correlativo",
                "Item.Correlativo",
                "CorrelativoItem",
            ],
        )
        missing2: list[str] = []
        if not col_a:
            missing2.append("CodigoExterno (o equivalente)")
        if not col_b:
            missing2.append("Correlativo / ItemCorrelativo (o equivalente)")
        if missing2:
            die(
                "ERROR: No puedo construir ID único. Faltan columnas: "
                + ", ".join(missing2)
                + f"\nColumnas detectadas ({len(df.columns)}): {list(df.columns)[:40]}{' ...' if len(df.columns) > 40 else ''}"
            )

    df = df.copy()
    df[id_field] = (
        df[col_a].astype(str).str.strip() + "-" + df[col_b].astype(str).str.strip()
    )
    print(f"Columna '{id_field}' creada ({col_a}-{col_b}).")
    return df


def sanitize_value(v: Any) -> Any:
    if v is None or v is pd.NA:
        return None

    if isinstance(v, (pd.Timestamp, datetime)):
        try:
            return v.isoformat()
        except Exception:
            return str(v)

    if isinstance(v, date):
        try:
            return v.isoformat()
        except Exception:
            return str(v)

    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return v

    if isinstance(v, (int, bool, str)):
        return v

    if isinstance(v, (list, tuple)):
        return [sanitize_value(x) for x in v]

    if isinstance(v, dict):
        return {str(k): sanitize_value(val) for k, val in v.items()}

    return str(v)


def sanitize_doc(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: sanitize_value(v) for k, v in doc.items()}


def dumps_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def make_session(_: OSConfig) -> requests.Session:
    return requests.Session()


def check_opensearch(session: requests.Session, cfg: OSConfig) -> None:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    r = session.get(cfg.url, auth=auth, verify=cfg.verify_ssl, timeout=cfg.timeout)
    r.raise_for_status()
    j = r.json()
    cluster = j.get("cluster_name", "?")
    version = (j.get("version") or {}).get("number", "?")
    print(f"OpenSearch OK: {cluster} | {version}")


def index_exists(session: requests.Session, cfg: OSConfig) -> bool:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    r = session.head(
        f"{cfg.url}/{cfg.index}", auth=auth, verify=cfg.verify_ssl, timeout=cfg.timeout
    )
    return r.status_code == 200


def bulk_request(
    session: requests.Session, cfg: OSConfig, ndjson: str
) -> dict[str, Any]:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    url = f"{cfg.url}/{cfg.index}/_bulk"
    headers = {"Content-Type": "application/x-ndjson"}
    r = session.post(
        url,
        headers=headers,
        data=ndjson.encode("utf-8"),
        auth=auth,
        verify=cfg.verify_ssl,
        timeout=cfg.timeout,
    )
    if r.status_code >= 400:
        body_preview = r.text[:1200]
        raise requests.HTTPError(
            f"{r.status_code} {r.reason} for url: {url}\nBody (primeros 1200 chars): {body_preview}",
            response=r,
        )
    return r.json()


def build_bulk_ndjson(
    records: list[dict[str, Any]], cfg: OSConfig, mode: str, id_field: str
) -> str:
    lines: list[str] = []
    for raw_doc in records:
        doc = sanitize_doc(raw_doc)
        _id = str(doc.get(id_field, "")).strip()
        if not _id:
            raise ValueError(f"Documento sin '{id_field}' (ID vacío).")

        if mode == "index":
            lines.append(dumps_json({"index": {"_index": cfg.index, "_id": _id}}))
            lines.append(dumps_json(doc))
        elif mode == "upsert":
            lines.append(dumps_json({"update": {"_index": cfg.index, "_id": _id}}))
            lines.append(dumps_json({"doc": doc, "doc_as_upsert": True}))
        else:
            raise ValueError(f"Modo desconocido: {mode}")

    return "\n".join(lines) + "\n"


def summarize_bulk_response(
    resp: dict[str, Any],
) -> tuple[int, int, list[dict[str, Any]]]:
    items = resp.get("items", [])
    ok = 0
    err = 0
    sample_errs: list[dict[str, Any]] = []

    for it in items:
        op, data = next(iter(it.items()))
        status = int(data.get("status", 0))
        if 200 <= status < 300:
            ok += 1
        else:
            err += 1
            if len(sample_errs) < 5:
                sample_errs.append({op: data})

    return ok, err, sample_errs


def validate_contract_or_die(df: pd.DataFrame, force: bool) -> None:
    res = validate_items_csv_contract(df)
    print("Contrato CSV (items) - validación:")
    print(f"  - filas: {res.stats.get('rows')} | columnas: {res.stats.get('cols')}")
    if not res.ok:
        eprint("❌ Contrato CSV FALLÓ. Motivos:")
        for msg in res.errors:
            eprint(f"  - {msg}")
        if force:
            eprint("⚠️ --force activado: se continúa de todas formas.")
            return
        die(
            "ABORTADO: CSV no cumple el contrato. Corrige el CSV o usa --force.", code=2
        )
    print("✅ Contrato CSV OK")


def bulk_load_with_result(
    *,
    input_path: str,
    sep: str = ",",
    batch_size: int = DEFAULT_BATCH_SIZE,
    mode: str = "upsert",
    id_field: str = "ID",
    create_id: bool = True,
    id_from: Optional[list[str]] = None,
    fail_on_error: bool = False,
    force_contract: bool = False,
) -> dict[str, Any]:
    """
    API interna para el pipeline/tests.
    Retorna un dict con resultados, sin levantar SystemExit a menos que sea fatal.
    """
    url = os.getenv("OPENSEARCH_URL", "").strip()
    index = os.getenv("OPENSEARCH_INDEX", "").strip()
    user = os.getenv("OPENSEARCH_USER", "admin").strip()
    password = (
        os.getenv("OPENSEARCH_PASS", "").strip()
        or os.getenv("OPENSEARCH_PASSWORD", "").strip()
    )

    if not url:
        return {"ok": False, "error": "Falta OPENSEARCH_URL"}
    if not index:
        return {"ok": False, "error": "Falta OPENSEARCH_INDEX"}
    if not password:
        return {"ok": False, "error": "Falta OPENSEARCH_PASS / OPENSEARCH_PASSWORD"}

    cfg = OSConfig(
        url=url, index=index, user=user, password=password, verify_ssl=False, timeout=30
    )
    session = make_session(cfg)

    # Leer CSV
    df = dataframe_from_csv(input_path, sep)

    # Contrato
    try:
        validate_contract_or_die(df, force=force_contract)
    except SystemExit as e:
        return {
            "ok": False,
            "error": "Contrato CSV falló",
            "exit_code": int(getattr(e, "code", 2) or 2),
        }

    # ID
    df = ensure_id_column(df, id_field, create_id=create_id, id_from=id_from)

    # Ping / index
    try:
        check_opensearch(session, cfg)
        if not index_exists(session, cfg):
            return {"ok": False, "error": f"Índice no existe: {cfg.index}"}
    except Exception as e:
        return {
            "ok": False,
            "error": f"No pude conectarme a OpenSearch: {e.__class__.__name__}: {e}",
        }

    total = int(len(df))
    ok_total = 0
    err_total = 0
    sample_errs_all: list[dict[str, Any]] = []

    try:
        for start in range(0, total, batch_size):
            end = min(start + batch_size, total)
            batch = df.iloc[start:end]
            records = batch.to_dict(orient="records")
            ndjson = build_bulk_ndjson(records, cfg, mode, id_field)
            resp = bulk_request(session, cfg, ndjson)
            ok, err, sample = summarize_bulk_response(resp)
            ok_total += ok
            err_total += err
            for it in sample:
                if len(sample_errs_all) < 10:
                    sample_errs_all.append(it)

            if err > 0 and fail_on_error:
                return {
                    "ok": False,
                    "total": total,
                    "ok_docs": ok_total,
                    "err_docs": err_total,
                    "sample_errors": sample_errs_all,
                    "error": "Bulk tuvo errores (fail_on_error=True)",
                }
    except Exception as e:
        return {
            "ok": False,
            "total": total,
            "ok_docs": ok_total,
            "err_docs": err_total,
            "sample_errors": sample_errs_all,
            "error": f"Excepción en bulk: {e.__class__.__name__}: {e}",
        }

    return {
        "ok": err_total == 0,
        "total": total,
        "ok_docs": ok_total,
        "err_docs": err_total,
        "sample_errors": sample_errs_all,
    }


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Carga CSV a OpenSearch usando Bulk (INDEX o UPSERT)."
    )
    p.add_argument("--input", required=True, help="Ruta del CSV")
    p.add_argument("--sep", default=os.getenv("CSV_SEP", ","), help="Separador CSV")
    p.add_argument(
        "--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Tamaño batch"
    )
    p.add_argument(
        "--mode", choices=["index", "upsert"], default=os.getenv("BULK_MODE", "upsert")
    )
    p.add_argument("--id-field", default=os.getenv("ID_FIELD", "ID"))
    p.add_argument("--create-id", action="store_true", help="Crea columna ID si falta")
    p.add_argument("--id-from", nargs=2, metavar=("COL_A", "COL_B"), default=None)
    p.add_argument("--fail-on-error", action="store_true")
    p.add_argument(
        "--force",
        action="store_true",
        help="No abortar aunque el CSV NO cumpla el contrato",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()

    # Nota: en CLI respetamos create-id tal como lo pases.
    # En el pipeline interno solemos forzar create_id=True para robustez.
    result = bulk_load_with_result(
        input_path=args.input,
        sep=args.sep,
        batch_size=args.batch_size,
        mode=args.mode,
        id_field=args.id_field,
        create_id=args.create_id,
        id_from=list(args.id_from) if args.id_from else None,
        fail_on_error=args.fail_on_error,
        force_contract=args.force,
    )

    if not result.get("ok"):
        err = result.get("error", "Bulk falló")
        die(f"ERROR: {err}", code=int(result.get("exit_code", 2) or 2))

    print(
        "Bulk terminado OK ✅ "
        f"(total={result.get('total')} OK={result.get('ok_docs')} ERR={result.get('err_docs')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
