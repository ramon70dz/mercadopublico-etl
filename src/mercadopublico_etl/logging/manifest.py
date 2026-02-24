from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class DayManifest:
    timestamp: str
    fecha: str
    estado: str

    rebuild: bool
    dry_run: bool
    validate: bool

    excel_path: str
    csv_path: str

    csv_rows: int
    csv_cols: int

    bulk_mode: str
    bulk_batch_size: int
    id_field: str
    create_id: bool

    opensearch_url: str
    opensearch_index: str

    bulk_executed: bool
    bulk_ok: Optional[int] = None
    bulk_err: Optional[int] = None
    bulk_message: Optional[str] = None


def write_manifest(manifest: DayManifest, manifests_dir: Path) -> Path:
    manifests_dir.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now().strftime("%H%M%S")
    out = manifests_dir / f"manifest_{manifest.fecha}_{manifest.estado}_{run_id}.json"

    out.write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return out
