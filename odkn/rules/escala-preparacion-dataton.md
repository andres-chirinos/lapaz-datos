---
type: Rule
title: Regla de Escala de Preparación 0..7 del Datatón con Tope Automático 0..5
description: Impone un tope automático estricto 0..5 (máximo actual 4) sobre las 94 metas U4SSC/D5 y reserva los niveles 6..7 para revisión humana.
tags:
- rule
- dataton
- u4ssc
- gobernanza
- revision-humana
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
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Escala de Preparación 0..7 del Datatón con Tope Automático 0..5

La escala institucional del Datatón Urbano Punto Cero abarca ocho niveles (`0..7`): `0` Sin datos, `1` Identificado, `2` Documentado, `3` Depurado, `4` Estandarizado/Georreferenciado, `5` Integrado/Publicable, `6` Validado por institución y `7` Oficializado/En producción.

**Política estricta de automatización**: el pipeline `lapaz-datos` aplica un **tope automático duro en `0..5`** (`nivel_actual <= 5`). Los niveles **`6..7` están prohibidos para generación automática** porque exigen **revisión humana institucional** formal, por lo que todas las filas mantienen `revision_humana_pendiente=True`. En el corte actual: `readiness_max_nivel=4`, `all_readiness_levels_le_5=true`, total=**94** metas (`con_datos=25`, `fuente_candidata=14`, `brecha=55`).[^ds-metas][^ds-sc]

### Resumen actual por desafío (D1–D5)

- **D1** (*La base digital de una ciudad que funciona*): total=`8`, `con_datos=3`, `fuente_candidata=3`, `brecha=2`, nivel `1`→`3` (`Depurado`, `revision_humana_pendiente=true`).
- **D2** (*Servicios urbanos inteligentes para una ciudad que aprende*): total=`12`, `con_datos=1`, `fuente_candidata=1`, `brecha=10`, nivel `1`→`1` (`Identificado`, `revision_humana_pendiente=true`).
- **D3** (*La estructura profunda de una ciudad de oportunidades y bienestar*): total=`32`, `con_datos=11`, `fuente_candidata=5`, `brecha=16`, nivel `1`→`1` (`Identificado`, `revision_humana_pendiente=true`).
- **D4** (*Sostenibilidad para una ciudad que respira, se mueve y resiste*): total=`39`, `con_datos=7`, `fuente_candidata=5`, `brecha=27`, nivel `1`→`1` (`Identificado`, `revision_humana_pendiente=true`).
- **D5** (*Educación urbana para una ciudad que aprende*): total=`3`, `con_datos=3`, `fuente_candidata=0`, `brecha=0`, nivel `1`→`2` (`Documentado`, `revision_humana_pendiente=true`).

Ver verificación reproducible en DuckDB: [Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md).

[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`.
[^ds-sc]: Concepto de dataset `datasets/dataton-desafios-scorecard.md`.
