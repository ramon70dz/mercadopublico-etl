import datetime as dt
import os
import random
import time
from urllib.parse import urlencode

import requests

BASE = "https://api.mercadopublico.cl/servicios/v1/publico"


class MercadoPublicoError(Exception):
    pass


def _get(path: str, params: dict, retries: int = 10) -> dict:
    ticket = os.getenv("API_TICKET")
    if not ticket:
        raise MercadoPublicoError("Falta API_TICKET. Configúralo en tu .env")

    params = {**params, "ticket": ticket}
    url = f"{BASE}/{path}.json?{urlencode(params)}"

    base_sleep = 1.5  # conservador para evitar 429/10500

    for attempt in range(1, retries + 1):
        r = requests.get(url, timeout=60)

        # 429: rate limit
        if r.status_code == 429:
            ra = r.headers.get("Retry-After")
            if ra and ra.isdigit():
                sleep_s = int(ra)
            else:
                sleep_s = min(90.0, base_sleep * (2 ** (attempt - 1))) + random.uniform(
                    0, 0.8
                )
            time.sleep(sleep_s)
            continue

        # 5xx: temporal, incluyendo el 10500 "peticiones simultáneas"
        if r.status_code in (500, 502, 503, 504):
            body = r.text[:800]
            if '"Codigo":10500' in body or "peticiones simult" in body.lower():
                sleep_s = min(90.0, 8.0 + (attempt * 2.0) + random.uniform(0, 1.0))
            else:
                sleep_s = min(60.0, base_sleep * (2 ** (attempt - 1))) + random.uniform(
                    0, 0.8
                )
            time.sleep(sleep_s)
            continue

        # Otros errores: no reintentar
        try:
            r.raise_for_status()
        except requests.HTTPError as e:
            raise MercadoPublicoError(
                f"HTTP {r.status_code} llamando {url}: {r.text[:300]}"
            ) from e

        # OK -> JSON
        try:
            return r.json()
        except ValueError as e:
            raise MercadoPublicoError(
                f"Respuesta no es JSON. url={url} body={r.text[:200]}"
            ) from e

    raise MercadoPublicoError(f"Demasiados reintentos (429/5xx). url={url}")


def licitaciones_por_fecha_y_estado(fecha: dt.date, estado: str = "todos") -> dict:
    # fecha en DDMMAAAA
    return _get("licitaciones", {"fecha": fecha.strftime("%d%m%Y"), "estado": estado})


def licitacion_detalle_por_codigo(codigo_externo: str) -> dict:
    # detalle por código externo
    return _get("licitaciones", {"codigo": codigo_externo})
