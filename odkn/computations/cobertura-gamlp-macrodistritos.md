---
type: Attested Computation
title: Cobertura de Observaciones GAMLP por Macrodistrito con Preservación de Residuos 1:0
description: Consulta DuckDB sancionada que cuantifica las observaciones del Anuario GAMLP en los 9 Macrodistritos oficiales preservando explícitamente los 4 residuos 1:0.
runtime: duckdb
parameters:
- name: bundle_dir
  type: string
  description: 'Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).'
tags:
- computation
- duckdb
- gamlp
- macrodistritos
- residuos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: obs-gamlp
  resource: /datasets/gamlp-anuario-observaciones.md
  title: Observaciones Normalizadas GAMLP
- id: ds-macro
  resource: /datasets/territorio-macrodistritos.md
  title: Territorio Macrodistritos
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/gamlp-anuario-observaciones.md
  - relation: prov:used
    path: /datasets/territorio-macrodistritos.md
  - relation: prov:used
    path: /crosswalks/macrodistritos-variantes-texto.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Cobertura de Observaciones GAMLP por Macrodistrito con Preservación de Residuos 1:0

Ejecuta un `LEFT JOIN` estricto desde [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) hacia [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) leyendo claves con `all_varchar=true` y exponiendo los residuos `1:0` bajo `RESIDUAL_1_0` (ver [Regla de Residuos Territoriales](../rules/residuos-territoriales.md)).[^obs-gamlp][^ds-macro]

# Computation

```sql
WITH obs AS (
  SELECT
    serie_id,
    categoria_id,
    TRY_CAST(anio AS INTEGER) AS anio,
    nivel_territorial,
    NULLIF(TRIM(macrodistrito_codigo), '') AS macro_cod,
    TRIM(unidad_territorial_raw) AS unidad_raw,
    TRY_CAST(NULLIF(TRIM(valor), '') AS DOUBLE) AS valor
  FROM read_csv('datasets/gamlp_observaciones.csv', header=true, all_varchar=true)
),
macros AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    macrodistrito_nombre,
    tipo
  FROM read_csv('datasets/territorio_macrodistritos.csv', header=true, all_varchar=true)
)
SELECT
  COALESCE(m.macro_cod, 'RESIDUAL_1_0') AS macrodistrito_codigo,
  COALESCE(m.macrodistrito_nombre, o.unidad_raw) AS macrodistrito_o_residuo,
  COALESCE(m.tipo, 'residual') AS tipo,
  COUNT(*) AS total_observaciones,
  COUNT(o.valor) AS observaciones_numericas,
  COUNT(DISTINCT o.serie_id) AS series_cubiertas,
  MIN(o.anio) AS anio_min,
  MAX(o.anio) AS anio_max
FROM obs o
LEFT JOIN macros m ON o.macro_cod = m.macro_cod
WHERE o.nivel_territorial = 'macrodistrito'
GROUP BY 1, 2, 3
ORDER BY COALESCE(TRY_CAST(COALESCE(m.macro_cod, 'RESIDUAL_1_0') AS INTEGER), 99), 2;
```

[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.
[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`.
