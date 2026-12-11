# Modelo de 17 sectores con tasas de IVA por comprador (versión `_ivac`)

Versión paralela del modelo vigente (repositorio `eq_general`, 27-11-2026). No reemplaza ningún archivo: todos los nombres y las salidas llevan el sufijo `_ivac`.

## Archivos

| Carpeta | Archivo | Contenido |
|---|---|---|
| `data/` | `iva_comprador_2023_17sect.csv` | IVA no deducible por producto y comprador |
| `script/` | `build_iva_comprador.py` | Genera ese archivo desde `2023_Cuadros_111x181.xlsx` |
| `script/` | `cge_calib_chile_17_sect_23_ivac.gcn` | Especificación del modelo |
| `script/` | `config_modelo_chile_17sect_2023_ivac.yml` | Configuración |
| `script/` | `gecon_chile_17_sect_23_ivac.Rmd` | Calibración |
| `script/` | `calculo_pib_17_sect_23_ivac.Rmd` | PIB e IVA de la base por comprador |
| `script/` | `eval_shocks_17_sect_23_ivac.Rmd` | Shocks, con descomposición del IVA por comprador |
| `script/` | `eval_cierres_17_sect_23_ivac.Rmd` | Reglas de cierre |

`sens_consumo_comercio.Rmd` no se modificó: toma los objetos que estén en memoria.

## Cómo ejecutarlo

1. Copiar `data/` y `script/` sobre las carpetas del mismo nombre del repositorio.
2. Ejecutar en una sesión nueva, en este orden: `gecon_chile…_ivac`, `calculo_pib…_ivac`, `eval_shocks…_ivac`, `eval_cierres…_ivac`.
3. Prueba de regresión: con `iva: asignacion: "regla_tope"` en el YAML, el modelo debe devolver los resultados vigentes. Volver luego a `"por_comprador"`.

## Especificación

Con `Pf = p + mu_f·pmg + tau_e·IPC` y `pbint = p + mu_i·pmg`:

- Hogares: `pq = Pf·(1 + t_iva_h + t_adic)`; es el precio de la utilidad y del IPC.
- Gobierno: `pqg = Pf·(1 + t_iva_g)`.
- Inversión: `pqi = Pf·(1 + t_iva_i)`.
- Insumo `p` de la actividad `s`: `pint + t_iva_int[p,s]·pbint`, con `pint = pbint + kappa_e·tau_e·IPC`.

`VAT_s` es el IVA no recuperado de cada actividad. `VAT_hog`, `VAT_gob`, `VAT_inv` y `VAT_int` suman `VAT`. La SAM no cambia. El alza del IVA multiplica las cuatro familias de tasas por 20/19.

## Verificación realizada

gEcon no estaba disponible en el entorno de trabajo. El `.gcn` se tradujo a un sistema de ecuaciones con un programa independiente que deriva las condiciones de primer orden y lo resuelve.

- El mismo programa, aplicado al `.gcn` vigente, reproduce a cuatro decimales los cinco shocks y los diez casos de cierre de `main.tex`.
- El `.gcn` nuevo (1.532 ecuaciones e igual número de variables) con `regla_tope` devuelve esos mismos resultados.
- Con `por_comprador`, el equilibrio base replica la SAM (desvío relativo máximo de 1e-5, atribuible al piso numérico de exportaciones); se cumplen la homogeneidad de grado cero y la balanza de pagos, y la descomposición fiscal no deja residuo.
- Los archivos de R se revisaron en su sintaxis y en la correspondencia de parámetros y variables con el `.gcn`, pero **no se han ejecutado**.

## Valores esperados con `por_comprador`

Puntos del PIB nominal inicial; erosión y PIB real en %. En la rebaja del IDPC, la erosión es la compensación de la pérdida mecánica. Entre paréntesis, el valor con `regla_tope`.

### Cierre central

| Shock | Variación total | Efecto tasa | Efecto base | Efecto precio | Erosión total | PIB real |
|---|---|---|---|---|---|---|
| IVA 19% a 20% | 0.2241 (0.2620) | 0.4406 (0.4411) | -0.1218 (-0.0932) | -0.0947 (-0.0859) | 49.1 (40.6) | -0.4047 (-0.3388) |
| IDPC 27% a 26% | -0.1283 (-0.1300) | -0.1617 (-0.1617) | 0.0356 (0.0338) | -0.0021 (-0.0021) | 20.7 (19.6) | 0.1360 (0.1343) |
| PIT +10% | 0.1505 (0.1590) | 0.1810 (0.1810) | -0.0294 (-0.0210) | -0.0010 (-0.0010) | 16.8 (12.2) | -0.1041 (-0.0958) |
| Específicos a combustibles +10% | 0.0538 (0.0579) | 0.0932 (0.0932) | -0.0293 (-0.0263) | -0.0101 (-0.0090) | 42.3 (37.9) | -0.0927 (-0.0903) |
| Rebaja del IDPC y alza del PIT | 0.0195 (0.0243) | 0.0183 (0.0183) | 0.0034 (0.0081) | -0.0021 (-0.0021) | no aplica | 0.0185 (0.0232) |

### Alza del IVA: recaudación del IVA por comprador

| Comprador | Efecto tasa | Efecto base | Efecto precio | Variación |
|---|---|---|---|---|
| Hogares | 0.3182 (0.3069) | -0.0675 (-0.0544) | -0.0341 (-0.0304) | 0.2166 (0.2222) |
| Gobierno | 0.0079 (0.0114) | 0.0000 (0.0000) | -0.0009 (-0.0013) | 0.0071 (0.0101) |
| Inversión | 0.0334 (0.1105) | 0.0034 (0.0093) | -0.0036 (-0.0107) | 0.0332 (0.1091) |
| Uso intermedio | 0.0811 (0.0122) | -0.0047 (-0.0011) | -0.0086 (-0.0012) | 0.0677 (0.0100) |

### Reglas de cierre: variación total de la recaudación

| Regla | IVA | IDPC |
|---|---|---|
| Central | 0.2241 (0.2620) | -0.1283 (-0.1300) |
| Johansen | 0.2396 (0.2660) | -0.1291 (-0.1303) |
| Gasto público endógeno | 0.2225 (0.2354) | -0.1274 (-0.1200) |
| Transferencias endógenas | 0.2483 (0.2707) | -0.1391 (-0.1334) |
| Johansen con gasto público endógeno | 0.2106 (0.2297) | -0.1166 (-0.1166) |

## Supuestos y limitaciones

- El IVA de los cuadros es el no deducible. Las columnas de hogares incluyen las IPSFL, como en la SAM.
- El IVA de la construcción que compra la administración pública (0,1 miles de millones) sigue a ese consumo intermedio, que el modelo traslada a la inversión.
- El impuesto adicional a las bebidas se separa solo en los hogares; los 10,2 miles de millones que los cuadros registran en el uso intermedio de bebidas permanecen en el IVA.
- El coeficiente de margen de la demanda final sigue siendo común a los tres compradores.
- El alza supone que la proporción de IVA no recuperado de cada comprador se mantiene.
- Los cuadros registran IVA nulo en edificios residenciales; conviene contrastarlo con el formulario 29.

## Fuentes

- Banco Central de Chile, cuadros de oferta y utilización 2023, 111 actividades y 181 productos (cuadros 2, 5, 6, 11, 12, 24 y 25).
- Ebrill, L., Keen, M., Bodin, J.-P. y Summers, V. (2001), *The Modern VAT*, FMI, sobre la acumulación del impuesto en actividades exentas.
- Lofgren, H., Harris, R. y Robinson, S. (2002), modelo estándar del IFPRI, para el tratamiento de los márgenes.
