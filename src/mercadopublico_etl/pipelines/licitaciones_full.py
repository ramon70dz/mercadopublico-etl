from __future__ import annotations

import pickle
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests

from mercadopublico_etl.config.settings import ensure_dirs, settings


@dataclass
class Config:
    api_key: str
    timeout: int = 30
    max_retries: int = 4
    retry_sleep_sec: float = 2.0
    base_url: str = (
        "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
    )


def date_to_ddmmaaaa(fecha: date) -> str:
    return fecha.strftime("%d%m%Y")


def url_listado(cfg: Config, fecha: date, estado: str) -> str:
    fecha_api = date_to_ddmmaaaa(fecha)
    return f"{cfg.base_url}?fecha={fecha_api}&estado={estado}&ticket={cfg.api_key}"


def url_detalle(cfg: Config, codigo: str) -> str:
    return f"{cfg.base_url}?codigo={codigo}&ticket={cfg.api_key}"


def mp_get(
    session: requests.Session,
    url: str,
    timeout: int,
    max_retries: int,
    retry_sleep: float,
) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_retries + 1):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code >= 500:
                raise requests.HTTPError(f"{r.status_code} Server Error", response=r)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(retry_sleep * attempt)
                continue
            raise last_err


def checkpoint_path_for_date(fecha: date) -> Path:
    ensure_dirs()
    fname = f"mp_detalles_{fecha.strftime('%Y-%m-%d')}.pkl"
    return settings.checkpoints_dir / fname


def load_checkpoint(checkpoint_file: Path) -> Tuple[set, int]:
    if not checkpoint_file.exists():
        return set(), 0
    with checkpoint_file.open("rb") as f:
        data = pickle.load(f)
    processed = set(data.get("processed_codes", []))
    errors = int(data.get("errors", 0))
    return processed, errors


def save_checkpoint(checkpoint_file: Path, processed_codes: set, errors: int) -> None:
    ensure_dirs()
    data = {
        "processed_codes": list(processed_codes),
        "errors": errors,
        "updated_at": datetime.now().isoformat(),
    }
    with checkpoint_file.open("wb") as f:
        pickle.dump(data, f)


def parse_listado(payload: Dict[str, Any]) -> pd.DataFrame:
    listado = (
        payload.get("Listado")
        or payload.get("listado")
        or payload.get("ListadoLicitaciones")
        or payload.get("Licitaciones")
    )
    if listado is None:
        raise ValueError(
            f"No se encontró 'Listado' en payload. Keys={list(payload.keys())}"
        )
    if not isinstance(listado, list):
        raise ValueError("Listado no es lista")
    return pd.DataFrame(listado)


def extract_codigos_from_listado(df_listado: pd.DataFrame) -> List[str]:
    if "CodigoExterno" not in df_listado.columns:
        for alt in ["codigo", "Codigo", "CodigoLicitacion"]:
            if alt in df_listado.columns:
                return df_listado[alt].dropna().astype(str).tolist()
        raise ValueError(
            f"No encuentro columna CodigoExterno en listado. Columnas={df_listado.columns.tolist()}"
        )
    return df_listado["CodigoExterno"].dropna().astype(str).tolist()


def parse_detalle_to_row(payload: Dict[str, Any], codigo: str) -> Dict[str, Any]:
    listado = (
        payload.get("Listado")
        or payload.get("listado")
        or payload.get("Licitaciones")
        or payload.get("ListadoLicitaciones")
    )
    if not listado or not isinstance(listado, list):
        return {"CodigoExterno": codigo, "_raw": payload}

    detalle = listado[0] if len(listado) > 0 else {}
    if not isinstance(detalle, dict):
        detalle = {}

    detalle["CodigoExterno"] = detalle.get("CodigoExterno", codigo)
    return detalle


def extract_items(detalle: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    it = detalle.get("Items") or detalle.get("items")
    if isinstance(it, dict):
        listado = it.get("Listado") or it.get("listado")
        if isinstance(listado, list):
            for x in listado:
                if isinstance(x, dict):
                    row = dict(x)
                    row["CodigoExterno"] = detalle.get("CodigoExterno")
                    items.append(row)
    return items


def run_etl(fecha: date, estado: str = "todos", rebuild: bool = False) -> Path:
    """
    ETL FULL con checkpoint por fecha.

    rebuild=False:
      - usa checkpoint y puede reutilizar Excel existente si no hay nada nuevo.

    rebuild=True:
      - ignora checkpoint (procesa TODO de nuevo)
      - regenera Excel sí o sí
      - reescribe checkpoint al final
    """
    ensure_dirs()

    api_key = settings.mp_api_key
    if not api_key:
        raise SystemExit(
            "❌ Falta MP_API_KEY en tu .env (o MERCADOPUBLICO_API_KEY / TICKET)."
        )

    cfg = Config(
        api_key=api_key,
        timeout=settings.mp_timeout,
        max_retries=settings.mp_max_retries,
        retry_sleep_sec=settings.mp_retry_sleep_sec,
        base_url=settings.mp_base_url,
    )

    checkpoint_file = checkpoint_path_for_date(fecha)
    out_path = (
        settings.exports_dir / f"licitaciones_full_{fecha.strftime('%Y-%m-%d')}.xlsx"
    )

    print("▶ Iniciando ETL Mercado Público (FULL con checkpoint + items)...")
    print(f"▶ Consultando listado del día: {fecha.isoformat()} | estado={estado}")
    print(f"📌 Checkpoint del día: {checkpoint_file}")
    if rebuild:
        print(
            "🧱 REBUILD activado: ignorando checkpoint y regenerando Excel/Checkpoint desde cero."
        )

    session = requests.Session()

    # 1) Listado
    url = url_listado(cfg, fecha, estado)
    try:
        listado_payload = mp_get(
            session,
            url,
            timeout=cfg.timeout,
            max_retries=cfg.max_retries,
            retry_sleep=cfg.retry_sleep_sec,
        )
    except Exception as e:
        print(f"❌ Error consultando listado: {e}")
        raise SystemExit(1)

    if (
        isinstance(listado_payload, dict)
        and "Codigo" in listado_payload
        and "Mensaje" in listado_payload
    ):
        print(
            f"❌ API respondió error: Codigo={listado_payload.get('Codigo')} | Mensaje={listado_payload.get('Mensaje')}"
        )
        raise SystemExit(1)

    df_listado = parse_listado(listado_payload)
    codigos = extract_codigos_from_listado(df_listado)
    print(f"▶ Códigos encontrados: {len(codigos)}")

    # 2) Checkpoint
    if rebuild:
        processed, errors = set(), 0
    else:
        processed, errors = load_checkpoint(checkpoint_file)
        if processed:
            print(
                f"♻ Reanudando desde checkpoint del día: ya procesados {len(processed)}/{len(codigos)} | errores={errors}"
            )

        # Si ya estaba todo procesado y existe Excel, no tocarlo
        if out_path.exists() and len(processed) >= len(codigos):
            print(
                f"ℹ️ Nada nuevo que procesar hoy. Reutilizando Excel existente: {out_path}"
            )
            print(f"📁 Checkpoint final: {checkpoint_file}")
            return out_path

    detalles_rows: List[Dict[str, Any]] = []
    items_rows: List[Dict[str, Any]] = []

    t0 = time.time()
    total = len(codigos)

    for i, codigo in enumerate(codigos, start=1):
        if (not rebuild) and (codigo in processed):
            continue

        try:
            det_payload = mp_get(
                session,
                url_detalle(cfg, codigo),
                timeout=cfg.timeout,
                max_retries=cfg.max_retries,
                retry_sleep=cfg.retry_sleep_sec,
            )
            det_row = parse_detalle_to_row(det_payload, codigo)
            detalles_rows.append(det_row)

            its = extract_items(det_row)
            if its:
                items_rows.extend(its)

        except Exception:
            errors += 1
        finally:
            processed.add(codigo)

        if i % 25 == 0 or i == total:
            elapsed = int(time.time() - t0)
            print(
                f"▶ Progreso: {len(processed)}/{total} | errores: {errors} | elapsed(s): {elapsed}"
            )
            save_checkpoint(checkpoint_file, processed, errors)

    df_detalle = pd.json_normalize(detalles_rows, sep=".")
    df_items = pd.DataFrame(items_rows)

    print(
        f"▶ Items extraídos: {len(df_items)} | columnas: {len(df_items.columns) if len(df_items) > 0 else 0}"
    )

    # Guard extra: si NO rebuild y no trajimos nada nuevo, no rompas el Excel existente
    if (
        (not rebuild)
        and out_path.exists()
        and len(df_detalle) == 0
        and len(df_items) == 0
    ):
        print(
            f"ℹ️ Esta corrida no trajo detalles/items nuevos. Reutilizando Excel existente: {out_path}"
        )
        print(f"📁 Checkpoint final: {checkpoint_file}")
        return out_path

    # 4) Exportar Excel SIEMPRE con hoja items (aunque vacía)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_detalle.to_excel(writer, index=False, sheet_name="detalle_full")
        df_listado.to_excel(writer, index=False, sheet_name="listado")
        df_items.to_excel(writer, index=False, sheet_name="items")

    print(f"✅ Excel FULL generado: {out_path}")
    print(f"   - detalle_full: filas={len(df_detalle)} cols={len(df_detalle.columns)}")
    print(f"   - listado:      filas={len(df_listado)} cols={len(df_listado.columns)}")
    print(f"   - items:        filas={len(df_items)} cols={len(df_items.columns)}")
    print(f"📁 Checkpoint final: {checkpoint_file}")

    return out_path
