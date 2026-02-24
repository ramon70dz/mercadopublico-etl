# Data Contracts

## Items – CSV categorizado

Columnas obligatorias:

- Correlativo
- CodigoProducto
- CodigoCategoria
- Categoria
- NombreProducto
- Descripcion
- UnidadMedida
- Cantidad
- Adjudicacion
- CodigoExterno

---

## Reglas

- No columnas faltantes
- No columnas adicionales
- Cantidad >= 0
- CodigoExterno no nulo
- Tipos consistentes

---

## Política de Falla

Por defecto:
→ Abort pipeline

Override:
→ --force-contract
