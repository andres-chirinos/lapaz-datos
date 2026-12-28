---
type: Attested Computation
title: Perfil Ponderado por Días del Índice de Calidad del Aire por Estación
description: Consulta DuckDB sancionada que calcula el ICA histórico ponderado por días medidos, el máximo registrado y los meses en categoría Mala para las 3 estaciones de La Paz.
runtime: duckdb
parameters:
- name: bundle_dir
  type: string
  description: 'Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).'
tags:
- computation
- duckdb
- ambiente
- calidad-aire
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: ds-est
  resource: /datasets/calidad-aire-estaciones.md
  title: Estaciones de Calidad del Aire
- id: ds-men
  resource: /datasets/calidad-aire-mensual.md
  title: Serie Mensual de Calidad del Aire
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/calidad-aire-estaciones.md
  - relation: prov:used
    path: /datasets/calidad-aire-mensual.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Perfil Ponderado por Días del Índice de Calidad del Aire por Estación

Combina [Estaciones de Calidad del Aire](../datasets/calidad-aire-estaciones.md) con [Serie Mensual de Calidad del Aire](../datasets/calidad-aire-mensual.md) ponderando el promedio intensivo `ica_promedio` por `dias_medidos` para evitar sesgos por meses con baja cobertura muestral.[^ds-est][^ds-men]

# Computation

```sql
WITH est AS (
  SELECT
    estacion_id,
    estacion_nombre,
    macrodistrito_codigo,
    macrodistrito_nombre,
    distrito_codigo
  FROM read_csv('datasets/calidad_aire_estaciones.csv', header=true, all_varchar=true)
),
men AS (
  SELECT
    estacion_id,
    TRY_CAST(anio AS INTEGER) AS anio,
    TRY_CAST(ica_promedio AS DOUBLE) AS ica_promedio,
    TRY_CAST(ica_max AS DOUBLE) AS ica_max,
    TRY_CAST(dias_medidos AS INTEGER) AS dias_medidos,
    categoria_ica
  FROM read_csv('datasets/calidad_aire_mensual.csv', header=true, all_varchar=true)
)
SELECT
  e.estacion_id,
  e.estacion_nombre,
  e.macrodistrito_nombre,
  e.distrito_codigo,
  COUNT(*) AS meses_registrados,
  SUM(m.dias_medidos) AS total_dias_medidos,
  MIN(m.anio) AS anio_min,
  MAX(m.anio) AS anio_max,
  ROUND(SUM(m.ica_promedio * m.dias_medidos) / NULLIF(SUM(m.dias_medidos), 0), 2) AS ica_ponderado_dias,
  MAX(m.ica_max) AS ica_max_historico,
  SUM(CASE WHEN m.categoria_ica = 'Mala' THEN 1 ELSE 0 END) AS meses_categoria_mala
FROM men m
LEFT JOIN est e ON m.estacion_id = e.estacion_id
GROUP BY 1, 2, 3, 4
ORDER BY e.estacion_id;
```

[^ds-est]: Concepto de dataset `datasets/calidad-aire-estaciones.md`.
[^ds-men]: Concepto de dataset `datasets/calidad-aire-mensual.md`.
