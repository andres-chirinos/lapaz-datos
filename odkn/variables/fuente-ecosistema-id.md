---
type: Variable
title: Identificador de Fuente del Ecosistema (`fuente_id`)
description: Clave estable que identifica cada una de las 32 fuentes auditadas del ecosistema datos-bo, GAMLP y repositorios hermanos para La Paz.
resource: /datasets/datapackage.yaml#catalogo-fuentes-ecosistema/fuente_id
tags:
- variable
- fuentes
- datos-bo
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cls-eco
  resource: /classifications/fuentes-ecosistema.md
  title: Clasificación de Fuentes del Ecosistema
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/fuentes-ecosistema.md
  - predicate: skos:exactMatch
    path: /classifications/fuentes-ecosistema.md
---

# Identificador de Fuente del Ecosistema (`fuente_id`)

Conecta [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md) y [Catálogo de Fuentes](../datasets/catalogo-fuentes-ecosistema.md) con el registro controlado [Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md).[^dp-ds][^cls-eco]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#catalogo-fuentes-ecosistema/fuente_id`.
[^cls-eco]: Clasificación controlada `classifications/fuentes-ecosistema.md`.
