# Verificación independiente de MEGC-Chile

Programa en Python que resuelve el mismo archivo `.gcn` que utiliza gEcon y contrasta sus resultados con las salidas de R. No usa R ni gEcon. La corrida oficial del modelo sigue siendo la de los archivos `.Rmd`.

## Instalación y uso

Requiere Python 3.10 o superior. Desde `script/verificacion`:

```
pip install -r requirements.txt
python verificar.py --config ../config_modelo_chile_17sect_2023.yml
```

| Opción | Efecto |
|---|---|
| `--asignacion regla_tope` o `por_comprador` | Reemplaza `iva$asignacion` del YAML |
| `--sin-cierres` | Omite los cierres alternativos |
| `--sin-comparar` | Omite la comparación con las salidas de R |
| `--salida DIR` | Carpeta de los `.csv`; por defecto, `resultados` |

El programa informa cada prueba como `cumple` o `FALLA` y termina con código 0 si todas se cumplen y 1 en caso contrario. La corrida completa tarda cerca de 15 segundos.

## Pruebas

1. **Equilibrio base:** el sistema es cuadrado, la solución replica la SAM, se cumplen las ecuaciones de calibración del `.gcn`, la balanza de pagos (ley de Walras) y la homogeneidad de grado cero en precios.
2. **Shocks del YAML:** la descomposición en efectos tasa, base y precio no deja residuo y la brecha de la balanza de pagos no varía.
3. **Cierres alternativos:** cada cierre replica la base sin shock.
4. **Comparación con R:** lee `resultados_shocks…txt` y `resultados_cierres…txt` en las rutas del YAML y compara las columnas comunes. La tolerancia es de 0,00015 puntos en los montos, dado que R los informa con cuatro decimales, y de 0,02 puntos porcentuales en las razones `pct_*`.

## Archivos

| Archivo | Contenido |
|---|---|
| `gcn_modelo.py` | Lee el `.gcn`, expande conjuntos y sumatorias, deriva las condiciones de primer orden y resuelve con Newton, jacobiano analítico y matrices dispersas |
| `calibracion.py` | Calcula los parámetros desde la SAM, con los conjuntos, rutas y elasticidades del YAML |
| `indicadores.py` | PIB por el gasto y descomposición fiscal de Shapley |
| `verificar.py` | Programa principal |

## Alcance

**Cubre** las ecuaciones del `.gcn`, la lógica de la calibración, los shocks y los cierres.

**No cubre:**

- la ejecución de los `.Rmd`: la calibración está reescrita en Python, de modo que un error de R no se detecta por esta vía, salvo a través de la comparación de resultados;
- las restricciones de sintaxis propias del intérprete de gEcon, salvo una que sí se revisa: `SUM` no puede ir inmediatamente después de `*` o `/`;
- los análisis de sensibilidad;
- la validez económica de los supuestos, que son los mismos en ambos programas;
- los modelos de 12 sectores o sin cuenta de margen de comercio.

## Mantenimiento

- Un cambio en las **ecuaciones** del `.gcn` se incorpora sin modificar el programa, mientras no agregue parámetros o variables.
- Si se agregan **parámetros, variables o cambios en la calibración** de `gecon_chile_17_sect_23.Rmd`, deben replicarse en `calibracion.py`. Si falta alguno, el programa se detiene e indica su nombre.
- Los factores del shock combinado (IDPC y PIT) están escritos en `eval_shocks` y en `verificar.py`, no en el YAML: deben cambiarse en ambos.
- Conviene excluir del repositorio `script/verificacion/resultados/` y `__pycache__/`.

## Estado al 10 de diciembre de 2026

- **Modelo con tasas de IVA por comprador:** 1.532 ecuaciones; 13 de 13 pruebas cumplidas. Los cinco shocks y los diez casos de cierre coinciden con las salidas de R, con una diferencia máxima de 0,00005, atribuible al redondeo.
- **Asignación `regla_tope`:** con `--asignacion regla_tope`, el programa resuelve la especificación con una sola tasa por producto en la demanda final; sus resultados coinciden con las salidas de R de esa especificación.
- **Detección de errores:** el programa identificó cuatro alteraciones introducidas a propósito: ahorro externo sin indexar, tasa del Impuesto Adicional modificada, ecuación eliminada y cifra cambiada en la salida de R.

## Referencias

- Dixon, P. y Rimmer, M. (2013), sobre la validación de modelos de equilibrio general computable, en *Handbook of Computable General Equilibrium Modeling*.
- Dewatripont, M. y Michel, G. (1987), sobre cierre, homogeneidad y ley de Walras en modelos de equilibrio general aplicado.
- Shapley, L. (1953) y Sun, J. (1998), sobre la descomposición.
