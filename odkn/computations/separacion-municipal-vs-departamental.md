---
type: Attested Computation
title: Auditoría de Separación entre Indicadores Municipales (020101) y Contexto Departamental
description: Consulta DuckDB sancionada que audita la cobertura de fuentes e indicadores federados por nivel territorial sin mezclar cifras departamentales con el núcleo municipal 020101.
runtime: duckdb
parameters:
- name: bundle_dir
  type: string
  description: 'Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).'
tags:
- computation
- duckdb
- federado
- '020101'
- granularidad
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: ds-fed
  resource: /datasets/indicadores-federados-020101.md
  title: Indicadores Federados 020101
- id: ds-cat
  resource: /datasets/catalogo-fuentes-ecosistema.md
  title: Catálogo de Fuentes del Ecosistema
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/indicadores-federados-020101.md
  - relation: prov:used
    path: /datasets/catalogo-fuentes-ecosistema.md
  - relation: prov:used
    path: /crosswalks/codigos-dpa-20101-a-020101.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Auditoría de Separación entre Indicadores Municipales (020101) y Contexto Departamental

Desglosa [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md) junto a [Catálogo de Fuentes](../datasets/catalogo-fuentes-ecosistema.md) por `nivel_territorial`, verificando que el núcleo municipal y macrodistrital de La Paz (`020101`) permanezca estrictamente separado del contexto departamental y nacional.[^ds-fed][^ds-cat]

# Computation

```sql
WITH fed AS (
  SELECT
    fuente_id,
    fuente_nombre,
    tema,
    nivel_territorial,
    TRY_CAST(anio AS INTEGER) AS anio,
    TRY_CAST(NULLIF(TRIM(valor), '') AS DOUBLE) AS valor
  FROM read_csv('datasets/federado_indicadores.csv', header=true, all_varchar=true)
),
cat AS (
  SELECT
    fuente_id,
    estado,
    TRY_CAST(registros_lapaz AS BIGINT) AS registros_lapaz
  FROM read_csv('datasets/fuentes_catalogo.csv', header=true, all_varchar=true)
)
SELECT
  f.nivel_territorial,
  COUNT(DISTINCT f.fuente_id) AS fuentes_activas,
  COUNT(*) AS filas_indicadores,
  MIN(f.anio) AS anio_min,
  MAX(f.anio) AS anio_max,
  COUNT(DISTINCT f.tema) AS temas_cubiertos
FROM fed f
LEFT JOIN cat c ON f.fuente_id = c.fuente_id
GROUP BY 1
ORDER BY 1;
```

[^ds-fed]: Concepto de dataset `datasets/indicadores-federados-020101.md`.
[^ds-cat]: Concepto de dataset `datasets/catalogo-fuentes-ecosistema.md`.
