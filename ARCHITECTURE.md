# Arquitectura – Mercado Público ETL

## Diagrama Lógico

API Mercado Público
        ↓
ETL FULL (checkpoint)
        ↓
Excel FULL
        ↓
Transform → CSV categorizado
        ↓
Validación (Quality + Contract)
        ↓
OpenSearch Bulk
        ↓
Manifest + Logs

---

## Componentes

### Extract
- mp_client
- licitaciones_full
- checkpoint por fecha

### Transform
- categorize_items
- CSV parametrizable

### Validate
- QualityRules
- Data Contract (items)

### Load
- opensearch_bulk_load
- upsert/index
- creación automática de ID

### Observabilidad
- quality reports
- manifests
- logs estructurados

---

## Flujo Diario

run_daily
  → run_etl
  → generate CSV
  → validate + contract
  → bulk load
  → write manifest
