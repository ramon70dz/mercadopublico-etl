from __future__ import annotations

import argparse
import json
import math
import os
import sys
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth
from urllib3.exceptions import InsecureRequestWarning

# -----------------------------
# Config
# -----------------------------
DEFAULT_BATCH_SIZE = 1000


def _env_bool(name: str, default: bool = False) -> bool:
    v = (os.getenv(name) or "").strip().lower()
    if not v:
        return default
    return v in {"1", "true", "yes", "y", "on"}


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


# -----------------------------
# CSV Loading
# -----------------------------
def dataframe_from_csv(path: str, sep: str) -> pd.DataFrame:
    """
    CSV robusto:
    - engine='python' para tolerar filas "raras"
    - on_bad_lines='warn' para no reventar
    """
    return pd.read_csv(
        path,
        sep=sep,
        encoding="utf-8-sig",
        engine="python",
        on_bad_lines="warn",
    )


# -----------------------------
# Column utilities
# -----------------------------
def normalize_col(s: str) -> str:
    return (
        s.strip()
        .replace("\ufeff", "")
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
        .lower()
    )


def find_column(df: pd.DataFrame, candidates: Iterable[str]) -> str | None:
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
    id_from: list[str] | None = None,
) -> pd.DataFrame:
    """
    Si create_id=True y no existe id_field, crea:
      ID = <colA> + "-" + <colB>

    - Por defecto intenta: CodigoExterno + Correlativo / ItemCorrelativo / Item.Correlativo
    - Si entregas --id-from COLA COLB, usa eso explícitamente
    """
    if id_field in df.columns:
        return df

    if not create_id:
        die(
            f"ERROR: No existe columna '{id_field}'.\n"
            f"Opciones:\n"
            f"  - Re-exporta el CSV incluyendo '{id_field}'\n"
            f"  - O ejecuta con --create-id para crearla desde columnas existentes"
        )

    if id_from and len(id_from) == 2:
        col_a = find_column(df, [id_from[0]])
        col_b = find_column(df, [id_from[1]])
        missing = []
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
        col_a = find_column(df, ["CodigoExterno", "CódigoExterno", "codigo_externo"])
        col_b = find_column(
            df,
            [
                "Correlativo",
                "ItemCorrelativo",
                "Item Correlativo",
                "Item_Correlativo",
                "itemcorrelativo",
                "Item.Correlativo",
                "CorrelativoItem",
            ],
        )
        missing = []
        if not col_a:
            missing.append("CodigoExterno (o equivalente)")
        if not col_b:
            missing.append("Correlativo / ItemCorrelativo (o equivalente)")
        if missing:
            die(
                "ERROR: No puedo construir ID único. Faltan columnas: "
                + ", ".join(missing)
                + f"\nColumnas detectadas ({len(df.columns)}): {list(df.columns)[:40]}{' ...' if len(df.columns) > 40 else ''}"
            )

    df = df.copy()
    a = df[col_a].astype(str).str.strip()
    b = df[col_b].astype(str).str.strip()
    df[id_field] = a + "-" + b
    print(f"✅ Columna '{id_field}' creada ({col_a}-{col_b}).")
    return df


# -----------------------------
# JSON sanitization (NaN/Inf/NaT -> None)
# -----------------------------
def sanitize_value(v: Any) -> Any:
    if v is None:
        return None
    if v is pd.NA:
        return None

    if isinstance(v, (pd.Timestamp | datetime)):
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

    if isinstance(v, (int | bool | str)):
        return v

    if isinstance(v, (list | tuple)):
        return [sanitize_value(x) for x in v]

    if isinstance(v, dict):
        return {str(k): sanitize_value(val) for k, val in v.items()}

    return str(v)


def sanitize_doc(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: sanitize_value(v) for k, v in doc.items()}


def dumps_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


# -----------------------------
# OpenSearch helpers
# -----------------------------
def _configure_ssl_warnings(verify_ssl: bool) -> None:
    """
    Si verify_ssl=False (dev/local), suprimimos el warning para dejar salida limpia.
    """
    if not verify_ssl:
        warnings.simplefilter("ignore", InsecureRequestWarning)


def make_session(cfg: OSConfig) -> requests.Session:
    _configure_ssl_warnings(cfg.verify_ssl)
    return requests.Session()


def _request(
    session: requests.Session,
    method: str,
    url: str,
    cfg: OSConfig,
    *,
    json_body: dict[str, Any] | None = None,
) -> requests.Response:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    r = session.request(
        method,
        url,
        auth=auth,
        json=json_body,
        verify=cfg.verify_ssl,
        timeout=cfg.timeout,
    )
    return r


def check_opensearch(session: requests.Session, cfg: OSConfig) -> None:
    r = _request(session, "GET", cfg.url, cfg)
    r.raise_for_status()
    j = r.json()
    cluster = j.get("cluster_name", "?")
    version = (j.get("version") or {}).get("number", "?")
    print(f"✅ OpenSearch OK: {cluster} | {version}")


def index_exists(session: requests.Session, cfg: OSConfig) -> bool:
    r = _request(session, "HEAD", f"{cfg.url}/{cfg.index}", cfg)
    return r.status_code == 200


def create_index(session: requests.Session, cfg: OSConfig, id_field: str) -> None:
    """
    Crea un índice con mapping mínimo y dinámico.
    - id_field como keyword (para búsquedas exactas)
    - dynamic=true: el resto se infiere
    """
    body = {
        "settings": {
            "index": {
                "number_of_shards": int(os.getenv("OPENSEARCH_SHARDS", "1")),
                "number_of_replicas": int(os.getenv("OPENSEARCH_REPLICAS", "0")),
            }
        },
        "mappings": {
            "dynamic": True,
            "properties": {
                id_field: {"type": "keyword"},
                # Campo opcional, si existe en docs lo tomará bien
                "created_at": {"type": "date"},
            },
        },
    }

    r = _request(session, "PUT", f"{cfg.url}/{cfg.index}", cfg, json_body=body)
    if r.status_code >= 400:
        raise requests.HTTPError(
            f"{r.status_code} {r.reason} al crear índice {cfg.index}: {r.text[:800]}",
            response=r,
        )
    print(f"✅ Índice creado: {cfg.index}")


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
    records: list[dict[str, Any]],
    cfg: OSConfig,
    mode: str,
    id_field: str,
) -> str:
    lines: list[str] = []
    for raw_doc in records:
        doc = sanitize_doc(raw_doc)

        _id = str(doc.get(id_field, "")).strip()
        if not _id:
            raise ValueError(
                f"Documento sin '{id_field}' (ID vacío). No puedo indexar/upsert."
            )

        if mode == "index":
            action = {"index": {"_index": cfg.index, "_id": _id}}
            lines.append(dumps_json(action))
            lines.append(dumps_json(doc))
        elif mode == "upsert":
            action = {"update": {"_index": cfg.index, "_id": _id}}
            payload = {"doc": doc, "doc_as_upsert": True}
            lines.append(dumps_json(action))
            lines.append(dumps_json(payload))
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


# -----------------------------
# Public API (used by pipeline)
# -----------------------------
def bulk_load_with_result(
    input_path: Path,
    sep: str,
    mode: str,
    id_field: str,
    create_id: bool,
    batch_size: int = DEFAULT_BATCH_SIZE,
    verify_ssl: bool | None = None,
    auto_create_index: bool | None = None,
) -> tuple[int, int, int, str]:
    """
    Retorna:
      (exit_code, ok_total, err_total, message)
    """
    url = (os.getenv("OPENSEARCH_URL") or "").strip()
    index = (os.getenv("OPENSEARCH_INDEX") or "").strip()
    user = (os.getenv("OPENSEARCH_USER") or "admin").strip()
    password = (os.getenv("OPENSEARCH_PASS") or "").strip() or (
        os.getenv("OPENSEARCH_PASSWORD") or ""
    ).strip()

    if not url:
        return 2, 0, 0, "ERROR: Falta OPENSEARCH_URL"
    if not index:
        return 2, 0, 0, "ERROR: Falta OPENSEARCH_INDEX"
    if not password:
        return 2, 0, 0, "ERROR: Falta OPENSEARCH_PASS"

    if verify_ssl is None:
        verify_ssl = _env_bool("OPENSEARCH_VERIFY_SSL", default=False)

    if auto_create_index is None:
        auto_create_index = _env_bool("OPENSEARCH_AUTO_CREATE_INDEX", default=False)

    cfg = OSConfig(
        url=url,
        index=index,
        user=user,
        password=password,
        verify_ssl=bool(verify_ssl),
        timeout=30,
    )
    session = make_session(cfg)

    try:
        check_opensearch(session, cfg)
    except Exception as e:
        return (
            2,
            0,
            0,
            f"ERROR: No pude conectarme a OpenSearch. Detalle: {type(e).__name__}: {e}",
        )

    exists = index_exists(session, cfg)
    if not exists:
        if auto_create_index:
            try:
                create_index(session, cfg, id_field=id_field)
            except Exception as e:
                return (
                    2,
                    0,
                    0,
                    f"ERROR: No pude crear índice '{cfg.index}'. Detalle: {type(e).__name__}: {e}",
                )
        else:
            return 2, 0, 0, f"ERROR: El índice '{cfg.index}' NO existe."

    try:
        df = dataframe_from_csv(str(input_path), sep)
    except Exception as e:
        return 2, 0, 0, f"ERROR: No pude leer CSV. {type(e).__name__}: {e}"

    try:
        df = ensure_id_column(df, id_field, create_id)
    except SystemExit as e:
        return (
            int(getattr(e, "code", 2) or 2),
            0,
            0,
            "ERROR: No pude asegurar columna ID.",
        )

    print(
        f"✅ CSV leído: {input_path.name} | filas={len(df)} | columnas={len(df.columns)}"
    )

    total = len(df)
    ok_total = 0
    err_total = 0

    for start in range(0, total, batch_size):
        end = min(start + batch_size, total)
        batch = df.iloc[start:end]
        records = batch.to_dict(orient="records")

        try:
            ndjson = build_bulk_ndjson(records, cfg, mode, id_field)
            resp = bulk_request(session, cfg, ndjson)
        except Exception as e:
            return (
                2,
                ok_total,
                err_total,
                f"ERROR: Bulk request falló. {type(e).__name__}: {e}",
            )

        ok, err, sample = summarize_bulk_response(resp)
        ok_total += ok
        err_total += err

        done = end
        pct = (done / total) * 100.0
        took_ms = resp.get("took", 0)
        rate = (len(records) / (took_ms / 1000.0)) if took_ms else 0.0
        rate_str = f"{rate:.1f} docs/s" if rate else "?"

        print(
            f"▶ Bulk: {done}/{total} ({pct:.1f}%) | OK={ok_total} | ERR={err_total} | {rate_str}"
        )

        if err > 0 and sample:
            for it in sample:
                eprint("❌ Bulk error item:", json.dumps(it, ensure_ascii=False)[:700])

    if err_total > 0:
        return 2, ok_total, err_total, f"ERROR: Bulk terminó con errores: {err_total}"

    return 0, ok_total, err_total, "OK"


# -----------------------------
# CLI (standalone)
# -----------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Carga CSV a OpenSearch usando Bulk (INDEX o UPSERT)."
    )
    p.add_argument("--input", required=True, help="Ruta del CSV")
    p.add_argument(
        "--sep",
        default=os.getenv("CSV_SEP", ","),
        help="Separador CSV (default ',' o CSV_SEP)",
    )
    p.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help=f"Tamaño batch (default {DEFAULT_BATCH_SIZE})",
    )
    p.add_argument(
        "--mode",
        choices=["index", "upsert"],
        default=os.getenv("BULK_MODE", "upsert"),
        help="index o upsert (default: upsert)",
    )
    p.add_argument(
        "--id-field",
        default=os.getenv("ID_FIELD", "ID"),
        help="Nombre de columna ID (default: ID)",
    )
    p.add_argument("--create-id", action="store_true", help="Crea columna ID si falta")
    p.add_argument(
        "--id-from",
        nargs=2,
        metavar=("COL_A", "COL_B"),
        default=None,
        help="Columnas explícitas para armar ID: ID = COL_A + '-' + COL_B",
    )
    p.add_argument(
        "--verify-ssl",
        action="store_true",
        help="Verifica certificado TLS (recomendado en prod). Default: False (dev/local)",
    )
    p.add_argument(
        "--auto-create-index",
        action="store_true",
        help="Crea el índice automáticamente si no existe (útil en dev). Default: False.",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()

    code, ok_total, err_total, msg = bulk_load_with_result(
        input_path=Path(args.input),
        sep=args.sep,
        mode=args.mode,
        id_field=args.id_field,
        create_id=args.create_id,
        batch_size=args.batch_size,
        verify_ssl=args.verify_ssl,
        auto_create_index=args.auto_create_index,
    )

    if code != 0:
        eprint(msg)
        return int(code)

    print(f"✅ Bulk terminado OK (sin errores) | OK={ok_total} ERR={err_total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
