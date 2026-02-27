# src/main.py
# ETL Mercado Público (Licitaciones) - FULL con checkpoint + items
# - Soporta fecha en YYYY-MM-DD (CLI) y la convierte a ddmmaaaa (API)
# - Soporta CLI posicional y con flags --fecha --estado
# - Checkpoint para reanudar sin reprocesar
# - Exporta Excel: detalle_full, listado, items

from __future__ import annotations

import argparse
import os
import pickle
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd
import requests
from dotenv import load_dotenv

# =========================
# Config
# =========================


@dataclass
class Config:
    api_key: str
    timeout: int = 30
    max_retries: int = 4
    retry_sleep_sec: float = 2.0

    base_url: str = (
        "https://api.mercadopublico.cl/servicios/v1/publico/licitaciones.json"
    )


CHECKPOINT_DIR = "checkpoints"
CHECKPOINT_FILE = os.path.join(CHECKPOINT_DIR, "mp_detalles_checkpoint.pkl")


# =========================
# Helpers
# =========================


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def parse_fecha_cli_to_date(fecha_str: str) -> date:
    """
    Acepta:
      - YYYY-MM-DD  (ej 2026-02-19)
      - ddmmaaaa    (ej 19022026)  -> igual lo aceptamos y lo convertimos a date
    """
    fecha_str = fecha_str.strip()
    if len(fecha_str) == 8 and fecha_str.isdigit():
        # ddmmaaaa
        return datetime.strptime(fecha_str, "%d%m%Y").date()
    return datetime.strptime(fecha_str, "%Y-%m-%d").date()


def date_to_ddmmaaaa(fecha: date) -> str:
    return fecha.strftime("%d%m%Y")


def url_listado(cfg: Config, fecha: date, estado: str) -> str:
    # La API usa ddmmaaaa (documentado por ChileCompra)
    fecha_api = date_to_ddmmaaaa(fecha)
    # Ojo: el parámetro es "ticket" (tu API key)
    return f"{cfg.base_url}?fecha={fecha_api}&estado={estado}&ticket={cfg.api_key}"


def url_detalle(cfg: Config, codigo: str) -> str:
    # Para detalle por código no importa fecha (igual hay endpoint con "codigo=")
    return f"{cfg.base_url}?codigo={codigo}&ticket={cfg.api_key}"


def mp_get(
    session: requests.Session,
    url: str,
    timeout: int,
    max_retries: int,
    retry_sleep: float,
) -> dict[str, Any]:
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            r = session.get(url, timeout=timeout)
            # Si la API responde 500/503 a veces es transitorio
            if r.status_code >= 500:
                raise requests.HTTPError(f"{r.status_code} Server Error", response=r)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(retry_sleep * attempt)
                continue
            # B904: deja explícito que el error viene del request
            raise last_err from e

    # no debería llegar aquí, pero deja al type-checker tranquilo
    raise RuntimeError("mp_get: estado inesperado")


def load_checkpoint() -> tuple[set, int]:
    """
    Retorna (processed_codes_set, errors_count)
    """
    if not os.path.exists(CHECKPOINT_FILE):
        return set(), 0
    with open(CHECKPOINT_FILE, "rb") as f:
        data = pickle.load(f)
    processed = set(data.get("processed_codes", []))
    errors = int(data.get("errors", 0))
    return processed, errors


def save_checkpoint(processed_codes: set, errors: int) -> None:
    ensure_dir(CHECKPOINT_DIR)
    data = {
        "processed_codes": list(processed_codes),
        "errors": errors,
        "updated_at": datetime.now().isoformat(),
    }
    with open(CHECKPOINT_FILE, "wb") as f:
        pickle.dump(data, f)


def safe_get(d: dict[str, Any], path: str, default=None):
    """
    safe_get(detalle, "Comprador.NombreOrganismo")
    """
    cur = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


# =========================
# Parsing payloads
# =========================


def parse_listado(payload: dict[str, Any]) -> pd.DataFrame:
    """
    La API típicamente trae:
      payload["Listado"] (o "listado") etc.
    Como puede variar, intentamos detectar.
    """
    # Casos comunes:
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

    df = pd.DataFrame(listado)
    return df


def extract_codigos_from_listado(df_listado: pd.DataFrame) -> list[str]:
    """
    En listado comúnmente viene columna "CodigoExterno"
    """
    if "CodigoExterno" not in df_listado.columns:
        # intentos alternativos
        for alt in ["codigo", "Codigo", "CodigoLicitacion"]:
            if alt in df_listado.columns:
                return df_listado[alt].dropna().astype(str).tolist()
        raise ValueError(
            f"No encuentro columna CodigoExterno en listado. Columnas={df_listado.columns.tolist()}"
        )

    return df_listado["CodigoExterno"].dropna().astype(str).tolist()


def parse_detalle_to_row(payload: dict[str, Any], codigo: str) -> dict[str, Any]:
    """
    Para consulta por codigo, a menudo viene payload["Listado"][0] con estructura grande.
    """
    listado = (
        payload.get("Listado")
        or payload.get("listado")
        or payload.get("Licitaciones")
        or payload.get("ListadoLicitaciones")
    )
    if not listado or not isinstance(listado, list):
        # si no viene listado, devolvemos algo mínimo
        return {"CodigoExterno": codigo, "_raw": payload}

    detalle = listado[0] if len(listado) > 0 else {}
    if not isinstance(detalle, dict):
        detalle = {}

    # Dejamos el dict completo (sirve para aplanar después)
    detalle["CodigoExterno"] = detalle.get("CodigoExterno", codigo)
    return detalle


def extract_items(detalle: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Items suelen estar en detalle["Items"]["Listado"] o similar
    """
    items = []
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


# =========================
# Main ETL
# =========================


def run_etl(fecha: date, estado: str) -> None:
    load_dotenv()

    api_key = (
        os.getenv("MP_API_KEY")
        or os.getenv("MERCADOPUBLICO_API_KEY")
        or os.getenv("TICKET")
    )
    if not api_key:
        print("❌ Falta MP_API_KEY en tu .env (o variable de entorno).")
        print(
            "   Crea un archivo .env en la raíz del proyecto con: MP_API_KEY=TU_TICKET_REAL"
        )
        sys.exit(1)

    cfg = Config(api_key=api_key)

    print("▶ Iniciando ETL Mercado Público (FULL con checkpoint + items)...")
    print(f"▶ Consultando listado del día: {fecha.isoformat()} | estado={estado}")

    session = requests.Session()

    # 1) Listado del día/estado
    url = url_listado(cfg, fecha, estado)
    try:
        listado_payload = mp_get(
            session,
            url,
            timeout=cfg.timeout,
            max_retries=cfg.max_retries,
            retry_sleep=cfg.retry_sleep_sec,
        )
    except requests.HTTPError as e:
        # Mensaje útil si viene el body con Código/Mensaje
        resp = getattr(e, "response", None)
        body = ""
        if resp is not None:
            try:
                body = resp.text[:300]
            except Exception:
                body = ""
        print(f"❌ Error consultando listado: {e}")
        if body:
            print(f"   Body (primeros 300 chars): {body}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error consultando listado: {e}")
        sys.exit(1)

    # Si la API devuelve error JSON con "Codigo/Mensaje"
    if (
        isinstance(listado_payload, dict)
        and "Codigo" in listado_payload
        and "Mensaje" in listado_payload
    ):
        print(
            f"❌ API respondió error: Codigo={listado_payload.get('Codigo')} | Mensaje={listado_payload.get('Mensaje')}"
        )
        # Esta es tu situación típica con 10300 cuando el formato de fecha no es ddmmaaaa
        sys.exit(1)

    df_listado = parse_listado(listado_payload)
    codigos = extract_codigos_from_listado(df_listado)

    print(f"▶ Códigos encontrados: {len(codigos)}")

    # 2) Checkpoint
    processed, errors = load_checkpoint()
    if processed:
        print(
            f"♻ Reanudando desde checkpoint: ya procesados {len(processed)}/{len(codigos)} | errores={errors}"
        )

    detalles_rows: list[dict[str, Any]] = []
    items_rows: list[dict[str, Any]] = []

    t0 = time.time()
    total = len(codigos)

    for i, codigo in enumerate(codigos, start=1):
        if codigo in processed:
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
            # seguimos
        finally:
            processed.add(codigo)

        # progreso cada 25
        if i % 25 == 0 or i == total:
            elapsed = int(time.time() - t0)
            print(
                f"▶ Progreso: {len(processed)}/{total} | errores: {errors} | elapsed(s): {elapsed}"
            )
            save_checkpoint(processed, errors)
            print(f"💾 Checkpoint guardado: {CHECKPOINT_FILE}")

    # 3) Construir DataFrames
    df_detalle = pd.json_normalize(detalles_rows, sep=".")
    df_items = pd.DataFrame(items_rows)

    print(
        f"▶ Items extraídos: {len(df_items)} | columnas: {len(df_items.columns) if len(df_items) > 0 else 0}"
    )

    # 4) Exportar Excel
    fecha_out = fecha.strftime("%Y-%m-%d")
    out_name = f"licitaciones_full_{fecha_out}.xlsx"

    with pd.ExcelWriter(out_name, engine="openpyxl") as writer:
        # Ojo: Excel corta celdas a 32767 chars; pandas avisará si aplica.
        df_detalle.to_excel(writer, index=False, sheet_name="detalle_full")
        df_listado.to_excel(writer, index=False, sheet_name="listado")
        if len(df_items) > 0:
            df_items.to_excel(writer, index=False, sheet_name="items")

    print(f"✅ Excel FULL generado: {out_name}")
    print(f"   - detalle_full: filas={len(df_detalle)} cols={len(df_detalle.columns)}")
    print(f"   - listado:      filas={len(df_listado)} cols={len(df_listado.columns)}")
    print(f"   - items:        filas={len(df_items)} cols={len(df_items.columns)}")
    print(f"📁 Checkpoint final: {CHECKPOINT_FILE}")


def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="ETL Mercado Público - licitaciones FULL con checkpoint + items",
        add_help=True,
    )

    # Soporta posicionales:
    #   python src/main.py 2026-02-19 cerrada
    p.add_argument("fecha_pos", nargs="?", help="Fecha en YYYY-MM-DD (o ddmmaaaa)")
    p.add_argument(
        "estado_pos",
        nargs="?",
        help="Estado: todos|publicada|cerrada|desierta|adjudicada|revocada|suspendida|activas",
    )

    # Soporta flags:
    p.add_argument(
        "--fecha", dest="fecha_flag", help="Fecha en YYYY-MM-DD (o ddmmaaaa)"
    )
    p.add_argument("--estado", dest="estado_flag", help="Estado (igual a estado_pos)")

    return p


def main() -> int:
    parser = build_argparser()
    args = parser.parse_args()

    # Resolver fecha/estado (flags tienen prioridad)
    fecha_in = args.fecha_flag or args.fecha_pos
    estado_in = args.estado_flag or args.estado_pos

    if not fecha_in:
        # por defecto: hoy (local)
        fecha = date.today()
    else:
        try:
            fecha = parse_fecha_cli_to_date(fecha_in)
        except Exception:
            print(
                "❌ Fecha inválida. Usa YYYY-MM-DD (ej 2026-02-19) o ddmmaaaa (ej 19022026)."
            )
            return 2

    if not estado_in:
        estado = "todos"
    else:
        estado = str(estado_in).strip().lower()

    run_etl(fecha, estado)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
