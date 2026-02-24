import json
from pathlib import Path

from mercadopublico_etl.logging.manifest import DayManifest, write_manifest


def test_write_manifest_creates_json_file(tmp_path: Path):
    manifests_dir = tmp_path / "manifests"

    m = DayManifest(
        timestamp="2026-02-24T08:00:00",
        fecha="2026-02-24",
        estado="todos",
        rebuild=False,
        dry_run=True,
        validate=True,
        excel_path="C:/x.xlsx",
        csv_path="C:/y.csv",
        csv_rows=8,
        csv_cols=11,
        bulk_mode="upsert",
        bulk_batch_size=1000,
        id_field="ID",
        create_id=True,
        opensearch_url="https://localhost:9200",
        opensearch_index="licitaciones-items",
        bulk_executed=False,
        bulk_ok=None,
        bulk_err=None,
        bulk_message="DRY-RUN",
    )

    out = write_manifest(m, manifests_dir)

    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["fecha"] == "2026-02-24"
    assert data["csv_rows"] == 8
    assert data["bulk_message"] == "DRY-RUN"
