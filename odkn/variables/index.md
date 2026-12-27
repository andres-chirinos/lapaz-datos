# Variables

Variables semánticas selectivas vinculadas a contratos físicos Plane 0 bajo disciplina Contract-First DRY.

* [Código Municipal INE DPA (`020101`)](codigo-dpa-municipal.md) - Código geográfico oficial de 6 dígitos (con cero inicial preservado) del Municipio de Nuestra Señora de La Paz conforme a ine-dpa.
* [Código Oficial de Macrodistrito (`macrodistrito_codigo`)](macrodistrito-codigo.md) - Identificador oficial (1 a 9) de los Macrodistritos de Nuestra Señora de La Paz alineado con la clasificación macrodistritos-lapaz.
* [Código Oficial de Distrito Municipal (`distrito_codigo`)](distrito-codigo.md) - Identificador oficial (1 a 23) del Distrito Municipal de La Paz conforme a la Ley Municipal Autonómica 166/2016, estrictamente separado de distritos catastrales.
* [Identificador de Categoría Temática GAMLP (`categoria_id`)](categoria-tematica-id.md) - Código entero (1 a 9) de la categoría temática canónica del Anuario Estadístico Municipal de La Paz tras aplicar la reclasificación de dab_id=59.
* [Código Institucional Normalizado GAMLP (`fuente_codigo`)](fuente-gamlp-codigo.md) - Código institucional normalizado de la entidad productora en el catálogo GAMLP; las series coautorales unen múltiples códigos con '+' y se desagregan mediante crosswalk.
* [Identificador de Fuente del Ecosistema (`fuente_id`)](fuente-ecosistema-id.md) - Clave estable que identifica cada una de las 32 fuentes auditadas del ecosistema datos-bo, GAMLP y repositorios hermanos para La Paz.
* [Nivel Territorial Explícito (`nivel_territorial`)](nivel-territorial.md) - Etiqueta obligatoria que separa observaciones municipales (020101), macrodistritales, distritales municipales, distritales catastrales, de estación, departamentales y nacionales.
* [Índice de Calidad del Aire Promedio Mensual (`ica_promedio`)](ica-promedio.md) - Promedio mensual del Índice de Calidad del Aire (ICA) observado por estación verificada en el Municipio de Nuestra Señora de La Paz.
* [Valor Numérico de Observación Estadística (`valor`)](valor-observacion.md) - Medida numérica normalizada tras la conversión de formato numérico español (separador de miles '.' y decimal ',') y la nulificación auditable de tokens faltantes.
* [Superficie Geodésica Oficial en Hectáreas (`superficie_ha`)](superficie-geodesica-ha.md) - Área territorial real en hectáreas calculada mediante geodesia WGS84 (pyproj.Geod) sobre polígonos oficiales sin simplificar, corrigiendo el atributo bruto de Sur.

## Schema Index

| Resource | Column | Type | Local Variable | Relation |
| :--- | :--- | :--- | :--- | :--- |
| `calidad-aire-estaciones` | `distrito_codigo` | `string` | — | — |
| `calidad-aire-estaciones` | `estacion_id` | `string` | — | — |
| `calidad-aire-estaciones` | `estacion_nombre` | `string` | — | — |
| `calidad-aire-estaciones` | `fecha_max` | `date` | — | — |
| `calidad-aire-estaciones` | `fecha_min` | `date` | — | — |
| `calidad-aire-estaciones` | `fuente` | `string` | — | — |
| `calidad-aire-estaciones` | `ica_promedio` | `number` | — | — |
| `calidad-aire-estaciones` | `ica_ultimo` | `number` | — | — |
| `calidad-aire-estaciones` | `lat` | `number` | — | — |
| `calidad-aire-estaciones` | `lon` | `number` | — | — |
| `calidad-aire-estaciones` | `macrodistrito_codigo` | `string` | — | — |
| `calidad-aire-estaciones` | `macrodistrito_nombre` | `string` | — | — |
| `calidad-aire-estaciones` | `observaciones` | `integer` | — | — |
| `calidad-aire-mensual` | `anio` | `integer` | — | — |
| `calidad-aire-mensual` | `categoria_ica` | `string` | — | — |
| `calidad-aire-mensual` | `dias_medidos` | `integer` | — | — |
| `calidad-aire-mensual` | `estacion_id` | `string` | — | — |
| `calidad-aire-mensual` | `estacion_nombre` | `string` | — | — |
| `calidad-aire-mensual` | `ica_max` | `number` | — | — |
| `calidad-aire-mensual` | `ica_promedio` | `number` | [ica-promedio.md](ica-promedio.md) | — |
| `calidad-aire-mensual` | `mes` | `integer` | — | — |
| `catalogo-fuentes-ecosistema` | `cobertura_temporal` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `estado` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `fuente_id` | `string` | [fuente-ecosistema-id.md](fuente-ecosistema-id.md) | `dct:conformsTo` -> `/classifications/fuentes-ecosistema.md`; `skos:exactMatch` -> `/classifications/fuentes-ecosistema.md` |
| `catalogo-fuentes-ecosistema` | `motivo_catalogo` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `nivel_territorial` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `nombre` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `registros_lapaz` | `integer` | — | — |
| `catalogo-fuentes-ecosistema` | `repositorio` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `tema` | `string` | — | — |
| `catalogo-fuentes-ecosistema` | `url_externa` | `string` | — | — |
| `categorias-tematicas` | `code` | `string` | — | — |
| `categorias-tematicas` | `label` | `string` | — | — |
| `categorias-tematicas` | `notes` | `string` | — | — |
| `categorias-tematicas` | `parent_code` | `string` | — | — |
| `categorias-tematicas` | `valid_from` | `date` | — | — |
| `categorias-tematicas` | `valid_to` | `date` | — | — |
| `codigos-dpa-20101-a-020101` | `cardinality` | `string` | — | — |
| `codigos-dpa-20101-a-020101` | `rule_ref` | `string` | — | — |
| `codigos-dpa-20101-a-020101` | `source_code` | `string` | — | — |
| `codigos-dpa-20101-a-020101` | `target_code` | `string` | [codigo-dpa-municipal.md](codigo-dpa-municipal.md) | `dct:conformsTo` -> `ine-dpa:municipios`; `skos:exactMatch` -> `ine-dpa:municipios` |
| `codigos-dpa-20101-a-020101` | `valid_from` | `date` | — | — |
| `codigos-dpa-20101-a-020101` | `valid_to` | `date` | — | — |
| `codigos-dpa-20101-a-020101` | `weight` | `number` | — | — |
| `distritos-a-macrodistritos` | `cardinality` | `string` | — | — |
| `distritos-a-macrodistritos` | `rule_ref` | `string` | — | — |
| `distritos-a-macrodistritos` | `source_code` | `string` | — | — |
| `distritos-a-macrodistritos` | `target_code` | `string` | — | — |
| `distritos-a-macrodistritos` | `valid_from` | `date` | — | — |
| `distritos-a-macrodistritos` | `valid_to` | `date` | — | — |
| `distritos-a-macrodistritos` | `weight` | `number` | — | — |
| `distritos-municipales-lapaz` | `code` | `string` | — | — |
| `distritos-municipales-lapaz` | `label` | `string` | — | — |
| `distritos-municipales-lapaz` | `notes` | `string` | — | — |
| `distritos-municipales-lapaz` | `parent_code` | `string` | — | — |
| `distritos-municipales-lapaz` | `subalcaldia` | `string` | — | — |
| `distritos-municipales-lapaz` | `superficie_ha` | `number` | — | — |
| `distritos-municipales-lapaz` | `tipo` | `string` | — | — |
| `distritos-municipales-lapaz` | `valid_from` | `date` | — | — |
| `distritos-municipales-lapaz` | `valid_to` | `date` | — | — |
| `fuentes-ecosistema` | `code` | `string` | — | — |
| `fuentes-ecosistema` | `estado` | `string` | — | — |
| `fuentes-ecosistema` | `label` | `string` | — | — |
| `fuentes-ecosistema` | `nivel_territorial` | `string` | — | — |
| `fuentes-ecosistema` | `notes` | `string` | — | — |
| `fuentes-ecosistema` | `parent_code` | `string` | — | — |
| `fuentes-ecosistema` | `repositorio` | `string` | — | — |
| `fuentes-ecosistema` | `tema` | `string` | — | — |
| `fuentes-ecosistema` | `valid_from` | `date` | — | — |
| `fuentes-ecosistema` | `valid_to` | `date` | — | — |
| `fuentes-gamlp-normalizacion` | `cardinality` | `string` | — | — |
| `fuentes-gamlp-normalizacion` | `rule_ref` | `string` | — | — |
| `fuentes-gamlp-normalizacion` | `source_code` | `string` | — | — |
| `fuentes-gamlp-normalizacion` | `target_code` | `string` | — | — |
| `fuentes-gamlp-normalizacion` | `valid_from` | `date` | — | — |
| `fuentes-gamlp-normalizacion` | `valid_to` | `date` | — | — |
| `fuentes-gamlp-normalizacion` | `weight` | `number` | — | — |
| `fuentes-institucionales-gamlp` | `code` | `string` | — | — |
| `fuentes-institucionales-gamlp` | `label` | `string` | — | — |
| `fuentes-institucionales-gamlp` | `notes` | `string` | — | — |
| `fuentes-institucionales-gamlp` | `parent_code` | `string` | — | — |
| `fuentes-institucionales-gamlp` | `valid_from` | `date` | — | — |
| `fuentes-institucionales-gamlp` | `valid_to` | `date` | — | — |
| `gamlp-anuario-catalogo` | `anio_max` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `anio_min` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `categoria_id` | `integer` | [categoria-tematica-id.md](categoria-tematica-id.md) | `dct:conformsTo` -> `/classifications/categorias-tematicas.md`; `skos:exactMatch` -> `/classifications/categorias-tematicas.md` |
| `gamlp-anuario-catalogo` | `categoria_nombre` | `string` | — | — |
| `gamlp-anuario-catalogo` | `codigo_tabla` | `string` | — | — |
| `gamlp-anuario-catalogo` | `dab_anr_id` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `dab_id_actual` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `dab_id_ref_anr2` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `filas` | `integer` | — | — |
| `gamlp-anuario-catalogo` | `fuente_codigo` | `string` | [fuente-gamlp-codigo.md](fuente-gamlp-codigo.md) | `skos:closeMatch` -> `/classifications/fuentes-institucionales-gamlp.md` |
| `gamlp-anuario-catalogo` | `fuente_nombre` | `string` | — | — |
| `gamlp-anuario-catalogo` | `fuente_raw` | `string` | — | — |
| `gamlp-anuario-catalogo` | `nivel_territorial` | `string` | — | — |
| `gamlp-anuario-catalogo` | `notas_calidad` | `string` | — | — |
| `gamlp-anuario-catalogo` | `serie_id` | `string` | — | — |
| `gamlp-anuario-catalogo` | `titulo` | `string` | — | — |
| `gamlp-anuario-catalogo` | `unidad` | `string` | — | — |
| `gamlp-anuario-catalogo` | `url_descarga` | `string` | — | — |
| `gamlp-anuario-observaciones` | `anio` | `integer` | — | — |
| `gamlp-anuario-observaciones` | `categoria_id` | `integer` | — | — |
| `gamlp-anuario-observaciones` | `categoria_valor` | `string` | — | — |
| `gamlp-anuario-observaciones` | `codigo_tabla` | `string` | — | — |
| `gamlp-anuario-observaciones` | `dimension` | `string` | — | — |
| `gamlp-anuario-observaciones` | `distrito_codigo` | `string` | — | — |
| `gamlp-anuario-observaciones` | `estado_anio` | `string` | — | — |
| `gamlp-anuario-observaciones` | `indicador` | `string` | — | — |
| `gamlp-anuario-observaciones` | `macrodistrito_codigo` | `string` | — | — |
| `gamlp-anuario-observaciones` | `macrodistrito_nombre` | `string` | — | — |
| `gamlp-anuario-observaciones` | `nivel_territorial` | `string` | [nivel-territorial.md](nivel-territorial.md) | — |
| `gamlp-anuario-observaciones` | `serie_id` | `string` | — | — |
| `gamlp-anuario-observaciones` | `unidad` | `string` | — | — |
| `gamlp-anuario-observaciones` | `unidad_territorial_raw` | `string` | — | — |
| `gamlp-anuario-observaciones` | `valor` | `number` | [valor-observacion.md](valor-observacion.md) | — |
| `gamlp-anuario-observaciones` | `valor_raw` | `string` | — | — |
| `indicadores-federados-020101` | `anio` | `integer` | — | — |
| `indicadores-federados-020101` | `desagregacion` | `string` | — | — |
| `indicadores-federados-020101` | `distrito_codigo` | `string` | — | — |
| `indicadores-federados-020101` | `fuente_id` | `string` | — | — |
| `indicadores-federados-020101` | `fuente_nombre` | `string` | — | — |
| `indicadores-federados-020101` | `indicador` | `string` | — | — |
| `indicadores-federados-020101` | `macrodistrito_codigo` | `string` | — | — |
| `indicadores-federados-020101` | `nivel_territorial` | `string` | — | — |
| `indicadores-federados-020101` | `periodo` | `string` | — | — |
| `indicadores-federados-020101` | `repositorio` | `string` | — | — |
| `indicadores-federados-020101` | `tema` | `string` | — | — |
| `indicadores-federados-020101` | `unidad` | `string` | — | — |
| `indicadores-federados-020101` | `url_fuente` | `string` | — | — |
| `indicadores-federados-020101` | `valor` | `number` | — | — |
| `macrodistritos-lapaz` | `code` | `string` | — | — |
| `macrodistritos-lapaz` | `label` | `string` | — | — |
| `macrodistritos-lapaz` | `notes` | `string` | — | — |
| `macrodistritos-lapaz` | `num_distritos` | `integer` | — | — |
| `macrodistritos-lapaz` | `parent_code` | `string` | — | — |
| `macrodistritos-lapaz` | `superficie_ha` | `number` | — | — |
| `macrodistritos-lapaz` | `tipo` | `string` | — | — |
| `macrodistritos-lapaz` | `valid_from` | `date` | — | — |
| `macrodistritos-lapaz` | `valid_to` | `date` | — | — |
| `macrodistritos-variantes-texto` | `cardinality` | `string` | — | — |
| `macrodistritos-variantes-texto` | `rule_ref` | `string` | — | — |
| `macrodistritos-variantes-texto` | `source_code` | `string` | — | — |
| `macrodistritos-variantes-texto` | `target_code` | `string` | — | — |
| `macrodistritos-variantes-texto` | `valid_from` | `date` | — | — |
| `macrodistritos-variantes-texto` | `valid_to` | `date` | — | — |
| `macrodistritos-variantes-texto` | `weight` | `number` | — | — |
| `territorio-distritos` | `distrito_codigo` | `string` | [distrito-codigo.md](distrito-codigo.md) | `dct:conformsTo` -> `/classifications/distritos-municipales-lapaz.md`; `skos:exactMatch` -> `/classifications/distritos-municipales-lapaz.md` |
| `territorio-distritos` | `distrito_nombre` | `string` | — | — |
| `territorio-distritos` | `empresas_seprec` | `integer` | — | — |
| `territorio-distritos` | `estaciones_aire` | `integer` | — | — |
| `territorio-distritos` | `estaciones_combustible` | `integer` | — | — |
| `territorio-distritos` | `estaciones_teleferico` | `integer` | — | — |
| `territorio-distritos` | `macrodistrito_codigo` | `string` | — | — |
| `territorio-distritos` | `macrodistrito_nombre` | `string` | — | — |
| `territorio-distritos` | `ofertas_inmobiliarias` | `integer` | — | — |
| `territorio-distritos` | `oficinas_justicia` | `integer` | — | — |
| `territorio-distritos` | `poblacion_reciente` | `integer` | — | — |
| `territorio-distritos` | `precio_m2_venta_usd_mediana` | `number` | — | — |
| `territorio-distritos` | `puntos_financieros_asfi` | `integer` | — | — |
| `territorio-distritos` | `robos_2025` | `integer` | — | — |
| `territorio-distritos` | `subalcaldia` | `string` | — | — |
| `territorio-distritos` | `superficie_ha` | `number` | — | — |
| `territorio-distritos` | `tipo` | `string` | — | — |
| `territorio-macrodistritos` | `empresas_seprec` | `integer` | — | — |
| `territorio-macrodistritos` | `estaciones_aire` | `integer` | — | — |
| `territorio-macrodistritos` | `estaciones_combustible` | `integer` | — | — |
| `territorio-macrodistritos` | `estaciones_teleferico` | `integer` | — | — |
| `territorio-macrodistritos` | `macrodistrito_codigo` | `string` | [macrodistrito-codigo.md](macrodistrito-codigo.md) | `dct:conformsTo` -> `/classifications/macrodistritos-lapaz.md`; `skos:exactMatch` -> `/classifications/macrodistritos-lapaz.md` |
| `territorio-macrodistritos` | `macrodistrito_nombre` | `string` | — | — |
| `territorio-macrodistritos` | `num_distritos` | `integer` | — | — |
| `territorio-macrodistritos` | `ofertas_inmobiliarias` | `integer` | — | — |
| `territorio-macrodistritos` | `oficinas_justicia` | `integer` | — | — |
| `territorio-macrodistritos` | `poblacion_reciente` | `integer` | — | — |
| `territorio-macrodistritos` | `precio_m2_venta_usd_mediana` | `number` | — | — |
| `territorio-macrodistritos` | `puntos_financieros_asfi` | `integer` | — | — |
| `territorio-macrodistritos` | `robos_2025` | `integer` | — | — |
| `territorio-macrodistritos` | `superficie_ha` | `number` | [superficie-geodesica-ha.md](superficie-geodesica-ha.md) | — |
| `territorio-macrodistritos` | `superficie_ha_raw` | `number` | — | — |
| `territorio-macrodistritos` | `tipo` | `string` | — | — |
