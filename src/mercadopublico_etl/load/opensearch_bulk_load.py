from __future__ import annotations

import argparse
import json
import math
import os
import sys
import warnings
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests
from requests.auth import HTTPBasicAuth
from urllib3.exceptions import InsecureRequestWarning

from mercadopublico_etl.config.settings import settings


DEFAULT_BATCH_SIZE = 1000


@dataclass(frozen=True)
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


def dataframe_from_csv(path: Path, sep: str) -> pd.DataFrame:
    return pd.read_csv(
        str(path),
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
    id_from: Optional[List[str]] = None,
) -> pd.DataFrame:
    if id_field in df.columns:
        return df

    if not create_id:
        die(
            f"❌ No existe columna '{id_field}'.\n"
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
                "❌ No puedo construir ID único. Faltan columnas: "
                + ", ".join(missing)
                + f"\nColumnas detectadas ({len(df.columns)}): {list(df.columns)[:40]}{' ...' if len(df.columns) > 40 else ''}"
            )
    else:
        col_a = find_column(df, ["CodigoExterno", "CódigoExterno", "codigo_externo"])
        col_b = find_column(
            df,
            [
                "ItemCorrelativo",
                "Item Correlativo",
                "Item_Correlativo",
                "itemcorrelativo",
                "Item.Correlativo",
                "CorrelativoItem",
                "Correlativo",
            ],
        )
        missing = []
        if not col_a:
            missing.append("CodigoExterno (o equivalente)")
        if not col_b:
            missing.append(
                "ItemCorrelativo / Item.Correlativo / Correlativo (o equivalente)"
            )
        if missing:
            die(
                "❌ No puedo construir ID único. Faltan columnas: "
                + ", ".join(missing)
                + f"\nColumnas detectadas ({len(df.columns)}): {list(df.columns)[:40]}{' ...' if len(df.columns) > 40 else ''}"
            )

    df = df.copy()
    a = df[col_a].astype(str).str.strip()
    b = df[col_b].astype(str).str.strip()
    df[id_field] = a + "-" + b
    print(f"✅ Columna '{id_field}' creada ({col_a}-{col_b}).")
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


def sanitize_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: sanitize_value(v) for k, v in doc.items()}


def dumps_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def make_session() -> requests.Session:
    return requests.Session()


def _friendly_conn_error(cfg: OSConfig, exc: Exception) -> None:
    die(
        "❌ No pude conectarme a OpenSearch.\n"
        f"- URL: {cfg.url}\n"
        f"- Index: {cfg.index}\n"
        "Causas típicas:\n"
        "  - OpenSearch no está levantado / puerto no mapeado\n"
        "  - Estás usando https pero el servicio está en http (o viceversa)\n"
        "  - Firewall / antivirus bloqueando el puerto\n"
        f"Detalle: {type(exc).__name__}: {exc}"
    )


def _maybe_silence_insecure_warning(cfg: OSConfig) -> None:
    if not cfg.verify_ssl:
        warnings.simplefilter("ignore", InsecureRequestWarning)


def check_opensearch(session: requests.Session, cfg: OSConfig) -> Tuple[str, str]:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    try:
        r = session.get(cfg.url, auth=auth, verify=cfg.verify_ssl, timeout=cfg.timeout)
        r.raise_for_status()
        j = r.json()
    except requests.exceptions.RequestException as e:
        _friendly_conn_error(cfg, e)

    cluster = j.get("cluster_name", "?")
    version = (j.get("version") or {}).get("number", "?")
    return str(cluster), str(version)


def index_exists(session: requests.Session, cfg: OSConfig) -> bool:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    try:
        r = session.head(
            f"{cfg.url}/{cfg.index}",
            auth=auth,
            verify=cfg.verify_ssl,
            timeout=cfg.timeout,
        )
        return r.status_code == 200
    except requests.exceptions.RequestException as e:
        _friendly_conn_error(cfg, e)
    return False


def create_index(session: requests.Session, cfg: OSConfig) -> None:
    auth = HTTPBasicAuth(cfg.user, cfg.password)

    body = {
        "settings": {"index": {"number_of_shards": 1, "number_of_replicas": 0}},
        "mappings": {
            "dynamic": True,
            "dynamic_templates": [
                {
                    "strings_as_text_and_keyword": {
                        "match_mapping_type": "string",
                        "mapping": {
                            "type": "text",
                            "fields": {
                                "keyword": {"type": "keyword", "ignore_above": 256}
                            },
                        },
                    }
                },
                {
                    "numbers_as_double": {
                        "match_mapping_type": "double",
                        "mapping": {"type": "double"},
                    }
                },
                {
                    "longs_as_long": {
                        "match_mapping_type": "long",
                        "mapping": {"type": "long"},
                    }
                },
            ],
            "properties": {
                "ID": {"type": "keyword"},
                "CodigoExterno": {"type": "keyword"},
                "Categoria": {"type": "keyword"},
            },
        },
    }

    try:
        r = session.put(
            f"{cfg.url}/{cfg.index}",
            auth=auth,
            verify=cfg.verify_ssl,
            timeout=cfg.timeout,
            headers={"Content-Type": "application/json"},
            data=json.dumps(body),
        )
        if r.status_code >= 400:
            die(
                f"❌ Error creando índice '{cfg.index}': {r.status_code} {r.reason}\n{r.text[:1200]}"
            )
        print(f"✅ Índice creado: {cfg.index}")
    except requests.exceptions.RequestException as e:
        _friendly_conn_error(cfg, e)


def bulk_request(
    session: requests.Session, cfg: OSConfig, ndjson: str
) -> Dict[str, Any]:
    auth = HTTPBasicAuth(cfg.user, cfg.password)
    url = f"{cfg.url}/{cfg.index}/_bulk"
    headers = {"Content-Type": "application/x-ndjson"}

    try:
        r = session.post(
            url,
            headers=headers,
            data=ndjson.encode("utf-8"),
            auth=auth,
            verify=cfg.verify_ssl,
            timeout=cfg.timeout,
        )
    except requests.exceptions.RequestException as e:
        _friendly_conn_error(cfg, e)

    if r.status_code >= 400:
        body_preview = r.text[:1200]
        raise requests.HTTPError(
            f"{r.status_code} {r.reason} for url: {url}\nBody (primeros 1200 chars): {body_preview}",
            response=r,
        )

    return r.json()


def build_bulk_ndjson(
    records: List[Dict[str, Any]],
    cfg: OSConfig,
    mode: str,
    id_field: str,
) -> str:
    lines: List[str] = []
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
    resp: Dict[str, Any],
) -> Tuple[int, int, List[Dict[str, Any]]]:
    items = resp.get("items", [])
    ok = 0
    err = 0
    sample_errs: List[Dict[str, Any]] = []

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


def bulk_load_with_result(
    input_path: Path,
    *,
    sep: str = ",",
    batch_size: int = DEFAULT_BATCH_SIZE,
    mode: str = "upsert",
    id_field: str = "ID",
    create_id: bool = False,
    id_from: Optional[List[str]] = None,
    fail_on_error: bool = False,
    cfg: Optional[OSConfig] = None,
    auto_create_index: bool = True,
) -> Tuple[int, int, int, str]:
    """
    Retorna: (exit_code, ok_total, err_total, message)
    """
    if cfg is None:
        if not settings.opensearch_url:
            return 2, 0, 0, "Falta OPENSEARCH_URL"
        if not settings.opensearch_index:
            return 2, 0, 0, "Falta OPENSEARCH_INDEX"
        if not settings.opensearch_password:
            return 2, 0, 0, "Falta OPENSEARCH_PASS/OPENSEARCH_PASSWORD"

        cfg = OSConfig(
            url=settings.opensearch_url,
            index=settings.opensearch_index,
            user=settings.opensearch_user,
            password=settings.opensearch_password,
            verify_ssl=settings.opensearch_verify_ssl,
            timeout=settings.opensearch_timeout,
        )

    _maybe_silence_insecure_warning(cfg)

    session = make_session()

    try:
        cluster, version = check_opensearch(session, cfg)
        print(f"✅ OpenSearch OK: {cluster} | {version}")
    except SystemExit as e:
        return int(getattr(e, "code", 2) or 2), 0, 0, "No pude conectar a OpenSearch"

    if not index_exists(session, cfg):
        if auto_create_index:
            print(f"ℹ️ Índice '{cfg.index}' no existe. Creándolo automáticamente...")
            try:
                create_index(session, cfg)
            except SystemExit as e:
                return int(getattr(e, "code", 2) or 2), 0, 0, "No pude crear índice"
        else:
            return 2, 0, 0, f"El índice '{cfg.index}' no existe"

    if not input_path.exists():
        return 2, 0, 0, f"No existe CSV: {input_path}"

    df = dataframe_from_csv(input_path, sep)
    df = ensure_id_column(df, id_field, create_id, id_from=id_from)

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

        ndjson = build_bulk_ndjson(records, cfg, mode, id_field)
        try:
            resp = bulk_request(session, cfg, ndjson)
        except Exception as e:
            return (
                2,
                ok_total,
                err_total,
                f"bulk_request error: {type(e).__name__}: {e}",
            )

        ok, err, sample = summarize_bulk_response(resp)
        ok_total += ok
        err_total += err

        done = end
        pct = (done / total) * 100.0
        took_ms = resp.get("took", 0)
        rate = (len(records) / (took_ms / 1000.0)) if took_ms and took_ms > 0 else 0.0
        rate_str = f"{rate:.1f} docs/s" if rate else "?"

        print(
            f"▶ Bulk: {done}/{total} ({pct:.1f}%) | OK={ok_total} | ERR={err_total} | {rate_str}"
        )

        if err > 0:
            for it in sample:
                eprint("❌ Bulk error item:", json.dumps(it, ensure_ascii=False)[:700])
            if fail_on_error:
                return 2, ok_total, err_total, "Errores en bulk (fail-on-error)"

    if err_total > 0:
        print(f"⚠️ Terminado con errores: {err_total}")
        return 2, ok_total, err_total, "Bulk terminó con errores"

    print("✅ Bulk terminado OK (sin errores)")
    return 0, ok_total, err_total, "OK"


def bulk_load(*args, **kwargs) -> int:
    code, _, _, _ = bulk_load_with_result(*args, **kwargs)
    return int(code)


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
        "--fail-on-error",
        action="store_true",
        help="Si hay errores de bulk, terminar con exit code != 0",
    )
    p.add_argument(
        "--no-auto-create-index",
        action="store_true",
        help="No crear índice automáticamente si no existe",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)

    return bulk_load(
        input_path=input_path,
        sep=args.sep,
        batch_size=args.batch_size,
        mode=args.mode,
        id_field=args.id_field,
        create_id=args.create_id,
        id_from=args.id_from,
        fail_on_error=args.fail_on_error,
        auto_create_index=not args.no_auto_create_index,
    )


if __name__ == "__main__":
    raise SystemExit(main())
