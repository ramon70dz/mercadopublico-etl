# Mercado Público ETL
Sistema de extracción, transformación, validación y carga a OpenSearch
Autor: Proye
Estado: Activo

---

# 📌 Versión actual
v0.4.0

---

# 🧱 Arquitectura General

Pipeline diario:

1. Extract
   - ETL FULL desde API Mercado Público
   - Checkpoint por fecha
   - Rebuild opcional

2. Transform
   - Generación CSV items categorizados
   - Separador configurable

3. Validate
   - Reglas de calidad (QualityRules)
   - Data Contract estructural para items
   - Reportes JSON + TXT

4. Load
   - Bulk OpenSearch (index/upsert)
   - Creación automática de ID si no existe
   - Batch size configurable

5. Observabilidad
   - Manifest por día
   - Reporte de calidad persistente
   - Logs estructurados

6. Orquestación
   - run diario
   - run-range
   - dry-run
   - rebuild

7. Robustez
   - Tests (pytest)
   - Linter (ruff)
   - pre-commit hooks
   - CI (GitHub Actions)

---

# ✅ Etapas completadas

- [x] ETL FULL con checkpoint por fecha
- [x] Generación CSV categorizado
- [x] Bulk OpenSearch robusto
- [x] Creación automática de ID
- [x] Quality report estructurado
- [x] Data Contract de items
- [x] Integración contrato → quality report
- [x] Manifest por ejecución
- [x] run-range con resumen
- [x] Pre-commit + Ruff
- [x] CI workflow
- [x] Scripts PowerShell (check, run, range)

---

# 📊 Estructura de Persistencia

## Checkpoints
