from datetime import datetime

import pandas as pd
import pytest

from mercadopublico_etl.load.opensearch_bulk_load import ensure_id_column, sanitize_doc


def test_ensure_id_column_creates_id_from_codigoexterno_and_correlativo():
    df = pd.DataFrame(
        [
            {"CodigoExterno": "L-001", "Correlativo": 1, "NombreProducto": "A"},
            {"CodigoExterno": "L-001", "Correlativo": 2, "NombreProducto": "B"},
        ]
    )

    out = ensure_id_column(df, id_field="ID", create_id=True)

    assert "ID" in out.columns
    assert out.loc[0, "ID"] == "L-001-1"
    assert out.loc[1, "ID"] == "L-001-2"


def test_ensure_id_column_fails_when_missing_required_columns():
    df = pd.DataFrame([{"CodigoExterno": "L-001"}])  # falta correlativo

    with pytest.raises(SystemExit) as e:
        ensure_id_column(df, id_field="ID", create_id=True)

    assert int(e.value.code or 1) != 0


def test_sanitize_doc_removes_nan_inf_and_serializes_dates():
    doc = {
        "a": float("nan"),
        "b": float("inf"),
        "c": -float("inf"),
        "d": 123,
        "e": True,
        "f": "x",
        "g": pd.NA,
        "h": pd.Timestamp("2026-02-22"),
        "i": datetime(2026, 2, 22, 10, 30, 0),
        "j": {"k": float("nan"), "m": [float("inf"), 1.0]},
    }

    out = sanitize_doc(doc)

    assert out["a"] is None
    assert out["b"] is None
    assert out["c"] is None
    assert out["g"] is None

    # timestamps -> isoformat strings
    assert isinstance(out["h"], str) and out["h"].startswith("2026-02-22")
    assert isinstance(out["i"], str) and out["i"].startswith("2026-02-22")

    assert out["j"]["k"] is None
    assert out["j"]["m"][0] is None
    assert out["j"]["m"][1] == 1.0
