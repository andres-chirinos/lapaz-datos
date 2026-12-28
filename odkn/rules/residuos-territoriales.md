---
type: Rule
title: Regla de Preservación Explícita de Residuos Territoriales 1:0 y Límites Espaciales
description: Preserva sin descartes silenciosos las observaciones macrodistritales no poligonales como correspondencias 1:0 y documenta registros sin coordenadas y ajustes de borde.
tags:
- rule
- residuos
- integridad
- territorio
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cw-macro
  resource: /crosswalks/macrodistritos-variantes-texto.md
  title: Crosswalk de Variantes y Residuos de Macrodistritos
- id: ds-aire
  resource: /datasets/calidad-aire-estaciones.md
  title: Estaciones de Calidad del Aire
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Preservación Explícita de Residuos Territoriales 1:0 y Límites Espaciales

Un total de **168** observaciones macrodistritales del Anuario Estadístico GAMLP corresponden a agregados administrativos no asignables a un único polígono oficial. En lugar de descartarlas mediante `INNER JOIN`, se conservan con `macrodistrito_codigo = ''` y cardinalidad `1:0` en [Variantes de Macrodistritos](../crosswalks/macrodistritos-variantes-texto.md):[^cw-macro][^ds-aire]

- `Otro`: **130** observaciones preservadas con `macrodistrito_codigo` vacío (`1:0`).
- `Sur - Mallasa`: **10** observaciones preservadas con `macrodistrito_codigo` vacío (`1:0`).
- `Varios`: **15** observaciones preservadas con `macrodistrito_codigo` vacío (`1:0`).
- `Varios Macrodistritos`: **13** observaciones preservadas con `macrodistrito_codigo` vacío (`1:0`).

Adicionalmente, esta regla documenta tres salvaguardas espaciales sin invención de coordenadas:
- **Fiscalía (`portales-mp`)**: `1,381` robos sin coordenadas válidas o fuera del polígono permanecen en el total municipal pero no se proyectan sobre macrodistritos.
- **OBS-OJ (`directorio_atencion`)**: `5` oficinas sin coordenadas declaradas se omiten de la capa de puntos sin fabricar ubicaciones.
- **Estación `lpz-siarh-zona-sur`**: ajustada `228.7 m` al límite del Macrodistrito `Sur` (`Distrito 19`) en [Estaciones de Calidad del Aire](../datasets/calidad-aire-estaciones.md).

[^cw-macro]: Correspondencia 1:0 `crosswalks/macrodistritos-variantes-texto.md`.
[^ds-aire]: Concepto de dataset `datasets/calidad-aire-estaciones.md`.
