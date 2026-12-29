---
type: Attested Computation
title: Cobertura de Metas U4SSC y Verificación del Tope Automático 0..5 por Desafío (D1–D5)
description: Consulta DuckDB sancionada que agrega con_datos, fuente_candidata y brecha para los 5 desafíos del Datatón Punto Cero y asegura que todo nivel_actual cumpla <= 5.
runtime: duckdb
parameters:
- name: bundle_dir
  type: string
  description: 'Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).'
tags:
- computation
- duckdb
- dataton
- u4ssc
- metas
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: ds-metas
  resource: /datasets/dataton-metas-u4ssc.md
  title: Matriz de Metas U4SSC
- id: ds-sc
  resource: /datasets/dataton-desafios-scorecard.md
  title: Scorecard de Desafíos D1–D5
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/dataton-metas-u4ssc.md
  - relation: prov:used
    path: /datasets/dataton-desafios-scorecard.md
  - relation: prov:used
    path: /classifications/desafios-u4ssc.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Cobertura de Metas U4SSC y Verificación del Tope Automático 0..5 por Desafío (D1–D5)

Reconcilia [Metas U4SSC](../datasets/dataton-metas-u4ssc.md) contra [Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) leyendo ambos CSV con `all_varchar=true`, resume `con_datos`, `fuente_candidata` y `brecha` y **aborta con `error()`** si algún `nivel_actual` supera el tope automático `5` (ver [Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md)).[^ds-metas][^ds-sc]

# Computation

```sql
WITH metas AS (
  SELECT
    TRIM(meta_id) AS meta_id,
    TRIM(desafio) AS desafio,
    TRIM(estado_cobertura) AS estado_cobertura,
    TRY_CAST(nivel_antes AS INTEGER) AS nivel_antes,
    TRY_CAST(nivel_actual AS INTEGER) AS nivel_actual,
    LOWER(TRIM(revision_humana_pendiente)) = 'true' AS revision_humana_pendiente
  FROM read_csv('datasets/dataton_metas_u4ssc.csv', header=true, all_varchar=true)
),
scorecard AS (
  SELECT
    TRIM(desafio) AS desafio,
    titulo,
    TRY_CAST(nivel_antes AS INTEGER) AS sc_nivel_antes,
    TRY_CAST(nivel_actual AS INTEGER) AS sc_nivel_actual,
    nivel_actual_nombre
  FROM read_csv('datasets/dataton_desafios_scorecard.csv', header=true, all_varchar=true)
)
SELECT
  s.desafio,
  s.titulo,
  COUNT(m.meta_id) AS total_metas,
  SUM(CASE WHEN m.estado_cobertura = 'con_datos' THEN 1 ELSE 0 END) AS con_datos,
  SUM(CASE WHEN m.estado_cobertura = 'fuente_candidata' THEN 1 ELSE 0 END) AS fuente_candidata,
  SUM(CASE WHEN m.estado_cobertura = 'brecha' THEN 1 ELSE 0 END) AS brecha,
  s.sc_nivel_antes AS nivel_antes,
  s.sc_nivel_actual AS nivel_actual,
  s.nivel_actual_nombre,
  MAX(m.nivel_actual) AS max_nivel_meta,
  SUM(CASE WHEN m.revision_humana_pendiente THEN 1 ELSE 0 END) AS metas_revision_humana_pendiente,
  CASE
    WHEN COALESCE(s.sc_nivel_actual, -1) BETWEEN 0 AND 5
     AND COALESCE(MAX(m.nivel_actual), 0) BETWEEN 0 AND 5 THEN TRUE
    ELSE error('Tope automático 0..5 violado: nivel_actual > 5 requiere revisión humana')
  END AS cumple_tope_le_5
FROM scorecard s
LEFT JOIN metas m ON s.desafio = m.desafio
GROUP BY 1, 2, 7, 8, 9
ORDER BY s.desafio;
```

[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`.
[^ds-sc]: Concepto de dataset `datasets/dataton-desafios-scorecard.md`.
