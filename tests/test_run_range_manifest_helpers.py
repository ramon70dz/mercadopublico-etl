import json
from pathlib import Path

from mercadopublico_etl.pipelines.run_range import _manifest_csv_rows


def test_manifest_csv_rows_reads_rows(tmp_path: Path):
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps({"csv_rows": 123}), encoding="utf-8")

    assert _manifest_csv_rows(p) == 123


def test_manifest_csv_rows_returns_0_on_bad_json(tmp_path: Path):
    p = tmp_path / "manifest.json"
    p.write_text("{not valid json", encoding="utf-8")

    assert _manifest_csv_rows(p) == 0
