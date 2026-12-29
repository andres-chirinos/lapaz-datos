---
okf_version: '0.3'
title: La Paz Datos — Paquete Federado ODKN del Municipio de Nuestra Señora de La Paz (020101)
description: Paquete de conocimiento abierto ODKN v0.4 sobre OKF v0.3 que integra las 60 series del Anuario Estadístico Municipal del GAMLP, el Catálogo Estadístico SIT, cartografía oficial de 9 Macrodistritos y 23 Distritos, monitoreo de calidad del aire, metas U4SSC y educación urbana D5 del Datatón Punto Cero e indicadores federados del ecosistema datos-bo para el Municipio de Nuestra Señora de La Paz (020101).
license: CC-BY-4.0
x-odkn:
  base_uri: https://andres-chirinos.github.io/lapaz-datos/odkn/
  tlp_ceiling: TLP:CLEAR
  trust_policy: gradual
  prefixes:
    dct: http://purl.org/dc/terms/
    dcat: http://www.w3.org/ns/dcat#
    skos: http://www.w3.org/2004/02/skos/core#
    xkos: http://rdf-vocabulary.ddialliance.org/xkos#
    prov: http://www.w3.org/ns/prov#
    qudt: http://qudt.org/vocab/unit/
    schema: https://schema.org/
    wd: https://www.wikidata.org/wiki/
    epsg: https://epsg.io/
    ine-dpa: https://datos.bo/bundles/ine-dpa/
    datos-bo: https://datos.bo/bundles/
    gamlp: https://sitservicios.lapaz.bo/portal-estadistico/
    gamlp-anuario: https://andres-chirinos.github.io/datos-abiertos-lapaz/
    catalogo-lapaz: https://andres-chirinos.github.io/catalogo-lapaz/knowledge/
    dataton-lapaz: https://github.com/Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero/
    geodatos: https://andres-chirinos.github.io/geodatos/odkn/
    obscd: https://andres-chirinos.github.io/obscd/odkn/
    obs-oj: https://andres-chirinos.github.io/obs-organo-judicial/odkn/
    snis: https://github.com/andres-chirinos/snis/
    inmo: https://datos.bo/bundles/inmobiliaria-bo/
    seprec: https://datos.bo/bundles/seprec-data/
    comb: https://datos.bo/bundles/bo-combustible/
    ine-data: https://datos.bo/bundles/ine-data/
    ciencia: https://andres-chirinos.github.io/ciencia/knowledge/
    bocomex: https://github.com/andres-chirinos/bo-comex/
    sismos: https://github.com/andres-chirinos/sismos/bundles/consolidado/
  type_map:
    Classification: data
    Crosswalk: data
---

# La Paz Datos — Paquete Federado ODKN v0.4

Paquete autocontenido e interconectado de conocimiento abierto para el **Municipio de Nuestra Señora de La Paz** (código INE DPA `020101`, Wikidata `wd:Q1491`).

## Secciones

* [Datasets](datasets/index.md) - 15 conjuntos tabulares normalizados con contratos Frictionless v2, Table Schema 2.0 y ODCS v3.2.
* [Clasificaciones](classifications/index.md) - 7 listas controladas territoriales, temáticas, editoriales SIT, desafíos U4SSC y fuentes.
* [Correspondencias](crosswalks/index.md) - 5 tablas XKOS con vigencias semiabiertas, pesos de coautoría, emparejamiento SIT↔Anuario y residuos 1:0 explícitos.
* [Variables](variables/index.md) - 15 variables semánticas selectivas e índice Contract-First DRY generado por `odkn schema-index`.
* [Reglas](rules/index.md) - 10 reglas de calidad, normalización, deduplicación SIT, tope Datatón `0..5`, privacidad D5 y geodesia.
* [Computaciones](computations/index.md) - 5 consultas DuckDB reproducibles sobre las distribuciones CSV vendoreadas.
* [Registro de cambios](log.md) - Historial cronológico de construcción del paquete.
