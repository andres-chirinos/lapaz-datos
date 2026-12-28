---
type: Variable
title: Superficie Geodésica Oficial en Hectáreas (`superficie_ha`)
description: Área territorial real en hectáreas calculada mediante geodesia WGS84 (pyproj.Geod) sobre polígonos oficiales sin simplificar, corrigiendo el atributo bruto de Sur.
resource: /datasets/datapackage.yaml#territorio-macrodistritos/superficie_ha
tags:
- variable
- territorio
- geodesia
- superficie
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: rule-sur
  resource: /rules/correccion-superficie-sur.md
  title: Regla de Corrección de Superficie Sur
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Superficie Geodésica Oficial en Hectáreas (`superficie_ha`)

Cuantifica la superficie real en hectáreas en [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) y [Territorio Distritos](../datasets/territorio-distritos.md). Corrige el defecto histórico del atributo bruto `ha=2305` del Macrodistrito Sur (ver [Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md) y [Auditoría Territorial](../computations/auditoria-territorial-superficie.md)).[^dp-ds][^rule-sur]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-macrodistritos/superficie_ha`.
[^rule-sur]: Regla de auditoría `rules/correccion-superficie-sur.md`.
