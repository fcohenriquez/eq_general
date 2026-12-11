"""
Verificacion independiente de MEGC-Chile (17 sectores).

Resuelve en Python el mismo .gcn que usa gEcon, aplica las pruebas de consistencia del
modelo, evalua los shocks y los cierres alternativos del YAML y compara los resultados con
los archivos de texto que generan eval_shocks y eval_cierres en R.

Uso, desde script/verificacion:
    python verificar.py --config ../config_modelo_chile_17sect_2023.yml
Opciones:
    --asignacion regla_tope|por_comprador   reemplaza iva$asignacion del YAML
    --sin-cierres                           omite los cierres alternativos
    --sin-comparar                          omite la comparacion con las salidas de R
    --salida DIR                            carpeta de los .csv (por defecto, ./resultados)

Termina con codigo 0 si todas las pruebas se cumplen y 1 si alguna falla.
"""
import argparse
import os
import sys

import pandas as pd

from calibracion import calibrar, leer_config, ruta
from gcn_modelo import ModeloGcn
from indicadores import indicadores, iva_por_comprador, pib_gasto

TOL_SAM = 1e-4          # desvio relativo del equilibrio base respecto de la SAM
TOL_HOM = 1e-8          # homogeneidad de grado cero
TOL_PP = 1.5e-4         # diferencia con R en pp del PIB y %, dado el redondeo a 4 decimales
TOL_PCT = 2e-2          # diferencia con R en las razones pct_*, en puntos porcentuales
PROPIOS = {"IDPC": ["FIRMTAX"], "IVA": ["VAT"], "PIT": ["PITAX"], "TESP": ["TESP"], "IDPC+PIT": ["FIRMTAX", "PITAX"]}

pruebas = []


def prueba(nombre, valor, tolerancia):
    ok = valor <= tolerancia
    pruebas.append(ok)
    print(f"  [{'cumple' if ok else 'FALLA '}] {nombre}: {valor:.2e} (tolerancia {tolerancia:.1e})")


def definir_shocks(cfg, par):
    sd = cfg["shocks_default"]
    f = sd["fit"]
    escala = lambda claves, k: {c: par[c] * k for c in claves}
    tesp = sd["tesp"].get("productos")
    claves_t = [f"tau_e__{p}" for p in tesp] if tesp else [k for k in par if k.startswith("tau_e__")]
    return {
        "IDPC": {"fit": par["fit"] * (1 + f["cambio_puntos_tasa"] * f["participacion_idpc_en_firmtax"] / f["tasa_nominal_base"])},
        "IVA": escala([k for k in par if k.startswith("t_iva_") or k.startswith("t_iva__")], sd["iva"]["factor"]),
        "PIT": {"pit": par["pit"] * sd["pit"]["factor"]},
        "TESP": escala(claves_t, sd["tesp"]["factor"]),
        # Factores escritos directamente en eval_shocks (shock combinado), no en el YAML
        "IDPC+PIT": {"fit": par["fit"] * (1 - 0.615 * 0.01 / 0.27), "pit": par["pit"] * 1.07},
    }


def parametros_cierre(regla, savg):
    return {"sw_joh": float(regla["inversion"] == "johansen"), "sw_g": float(regla["fiscal"] == "gasto_endogeno"),
            "sw_tr": float(regla["fiscal"] == "transferencias_endogenas"), "SAVg_target": savg}


def leer_tablas_r(archivo, columna, titulo=""):
    """Tablas de knitr::kable cuyo encabezado parte con 'columna', bajo la seccion 'titulo'."""
    with open(archivo, encoding="utf-8") as f:
        lineas = f.read().splitlines()
    if titulo:
        ini = next((i for i, l in enumerate(lineas) if l.startswith(titulo)), None)
        if ini is None:
            return None
        fin = next((i for i in range(ini + 2, len(lineas)) if lineas[i].startswith("=====")), len(lineas))
        lineas = lineas[ini:fin]
    tabla = None
    for i, l in enumerate(lineas[:-1]):
        if l.split()[:1] == [columna] and set(lineas[i + 1].strip()) <= {"-", " "} and lineas[i + 1].strip():
            filas = []
            for m in lineas[i + 2:]:
                if not m.strip():
                    break
                filas.append(m.split())
            t = pd.DataFrame(filas, columns=l.split()).set_index(columna).apply(pd.to_numeric, errors="coerce")
            tabla = t if tabla is None else tabla.join(t[[c for c in t if c not in tabla]])
    return tabla


def comparar(nombre, propia, de_r):
    if de_r is None:
        print(f"  [omitida] {nombre}: no se encontro la tabla en el archivo de R")
        return
    cols = [c for c in propia.columns if c in de_r.columns and c not in ("resid_pp", "d_brecha_BdP")]
    filas = [f for f in propia.index if f in de_r.index]
    dif = (propia.loc[filas, cols] - de_r.loc[filas, cols]).abs()
    if dif.isna().to_numpy().any():
        pruebas.append(False)
        print(f"  [FALLA ] {nombre}: hay casos sin resultado en R")
        return
    razon = [c for c in cols if c.startswith("pct_")]
    otras = [c for c in cols if c not in razon]
    print(f"  {nombre}: {len(filas)} casos")
    prueba("    recaudacion (pp del PIB) y actividad (%)", dif[otras].to_numpy().max(), TOL_PP)
    prueba("    razones pct_* (puntos porcentuales)", dif[razon].to_numpy().max(), TOL_PCT)
    peor = dif[otras].stack().idxmax()
    print(f"           mayor diferencia en {peor[0]}, {peor[1]}: "
          f"Python {propia.loc[peor]:.4f}; R {de_r.loc[peor]:.4f}")


def main():
    ap = argparse.ArgumentParser(description="Verificacion independiente de MEGC-Chile (17 sectores)")
    ap.add_argument("--config", default="../config_modelo_chile_17sect_2023.yml")
    ap.add_argument("--asignacion", choices=["regla_tope", "por_comprador"])
    ap.add_argument("--sin-cierres", action="store_true")
    ap.add_argument("--sin-comparar", action="store_true")
    ap.add_argument("--salida", default="resultados")
    a = ap.parse_args()
    pd.set_option("display.width", 220, "display.max_columns", 40)

    cfg = leer_config(a.config)
    print(f"Modelo: {cfg['modelo']['version']}   .gcn: {os.path.basename(ruta(cfg, 'gcn'))}")
    m = ModeloGcn(ruta(cfg, "gcn"))
    espec = "por_comprador" if any(k.startswith("t_iva_h__") for k in m.nombres_par) else "unica"
    if a.asignacion:
        if espec == "unica":
            ap.error("--asignacion requiere el .gcn con IVA por comprador")
        cfg["iva"]["asignacion"] = a.asignacion
    c = calibrar(cfg, espec)
    print(f"Sistema: {len(m.ecuaciones)} ecuaciones y variables, {len(m.nombres_par)} parametros. "
          f"IVA: especificacion {espec}, asignacion {c.asignacion}.\n")

    # ------------------------------------------------------------------ equilibrio base
    print("1) Equilibrio base")
    sobran = [k for k in c.par if k not in m.parametros]
    if sobran:
        print(f"  Parametros calibrados que el .gcn no usa: {sobran[:8]}")
    inicial = {**c.inicial, **{k: 1.0 for k in m.nombres_var if k.startswith("lam")}}
    base = m.resolver(c.par, inicial)
    desvio = max(abs(base[k] - v) / max(abs(v), 1) for k, v in c.inicial.items() if k in base)
    prueba("replica de la SAM, desvio relativo maximo", desvio, TOL_SAM)
    cal = m.residuos_calibracion(c.par, base)
    prueba("ecuaciones de calibracion del .gcn, residuo maximo", max(abs(v) for v in cal.values()), 1e-3)
    n0 = pib_gasto(c, c.par, base, base)
    prueba("balanza de pagos (ley de Walras), miles de millones",
           abs(base["SAVext"] - (n0["M"] - n0["X"] + base["RNROW"])), 1e-2)
    k = cfg["pruebas_cierre"]["numerario_prueba_homogeneidad"]
    hom = m.resolver({**c.par, "cpi_num": c.par["cpi_num"] * k}, base)
    raiz = lambda v: v.split("__")[0]
    precios = [v for v in base if raiz(v) in ("p", "pq", "pqg", "pqi", "pint", "pbint", "pz", "pd", "pe", "pm", "w")
               or v in ("pk", "exr", "CPI", "pmg")]
    cantid = [v for v in base if raiz(v) in ("V", "D", "Q", "M", "EX", "DS", "Z", "FD", "XI", "LD") or v == "KD"]
    nominal = [v for v in ("Tax", "VAT", "FIRMTAX", "PITAX", "INC", "INGG", "INGF", "SAVg", "TOTAL_INVEST", "SAVext") if v in base]
    rel = lambda v, f: abs(hom[v] - f * base[v]) / max(abs(base[v]), 1)
    prueba(f"homogeneidad de grado cero (numerario x {k})",
           max([rel(v, k) for v in precios + nominal] + [rel(v, 1) for v in cantid]), TOL_HOM)
    print(f"  Recaudacion base: {100 * base['Tax'] / n0['PIB']:.4f}% del PIB ({n0['PIB']:.1f} miles de millones)\n")

    # ------------------------------------------------------------------ shocks
    print("2) Shocks, cierre central")
    shocks = definir_shocks(cfg, c.par)
    filas, comprador = {}, {}
    for nm, sh in shocks.items():
        ps = {**c.par, **sh}
        s = m.resolver(ps, base)
        filas[nm] = indicadores(c, c.par, ps, base, s, PROPIOS[nm])
        if espec == "por_comprador" and nm == "IVA":
            comprador = {q: 100 * v / n0["PIB"] for q, v in iva_por_comprador(c, c.par, ps, base, s).items()}
    res = pd.DataFrame(filas).T
    ver = ["dTax_pp", "ef_tasa_pp", "ef_base_pp", "ef_precio_pp", "pct_erosion", "pct_base_otros", "dPIB_real"]
    print(res[ver].round(4).to_string())
    prueba("residuo de la descomposicion fiscal (pp)", res["resid_pp"].abs().max(), 1e-8)
    prueba("variacion de la brecha de balanza de pagos", res["d_brecha_BdP"].abs().max(), 1e-5)
    os.makedirs(a.salida, exist_ok=True)
    sufijo = cfg["modelo"]["version"] + ("" if espec == "unica" else "_" + c.asignacion)
    res.rename_axis("choque").to_csv(os.path.join(a.salida, f"shocks_{sufijo}.csv"), float_format="%.8f")
    if comprador:
        t = pd.DataFrame(comprador, index=["ef_tasa_pp", "ef_base_pp", "ef_precio_pp"]).T
        t["dR_pp"] = t.sum(axis=1)
        print("\n  Alza del IVA por comprador (pp del PIB base):")
        print(t.round(4).to_string())
        t.rename_axis("comprador").to_csv(os.path.join(a.salida, f"iva_comprador_{sufijo}.csv"), float_format="%.8f")

    # ------------------------------------------------------------------ cierres
    cierres = {}
    if not a.sin_cierres:
        print("\n3) Cierres alternativos")
        ca = cfg["cierres_alternativos"]
        replica = 0.0
        for ch in ca["choques"]:
            filas = {}
            for nm, regla in ca["cierres"].items():
                pb = {**c.par, **parametros_cierre(regla, base["SAVg"] / base["CPI"])}
                b0 = m.resolver(pb, base)
                replica = max(replica, max(abs(b0[v] - base[v]) / max(abs(base[v]), 1) for v in base))
                ps = {**pb, **shocks[ch]}
                filas[nm] = indicadores(c, pb, ps, base, m.resolver(ps, base), PROPIOS[ch])
            cierres[ch] = pd.DataFrame(filas).T
            print(f"  Shock {ch}:")
            print(cierres[ch][ver].round(4).to_string())
            cierres[ch].rename_axis("cierre").to_csv(os.path.join(a.salida, f"cierres_{ch}_{sufijo}.csv"), float_format="%.8f")
        prueba("cada cierre replica la base sin shock, desvio relativo", replica, 1e-8)

    # ------------------------------------------------------------------ comparacion con R
    if not a.sin_comparar:
        print("\n4) Comparacion con las salidas de R")
        f_sh, f_ci = ruta(cfg, "resultados_output"), ruta(cfg, "resultados_cierres")
        if f_sh and os.path.exists(f_sh):
            with open(f_sh, encoding="utf-8") as f:
                texto = f.read()
            if espec == "por_comprador" and f"asignacion: {c.asignacion}" not in texto:
                print(f"  [aviso] {os.path.basename(f_sh)} no corresponde a la asignacion {c.asignacion}; no se compara")
                f_ci = None
            else:
                comparar("Shocks", res, leer_tablas_r(f_sh, "choque", "PRUEBAS DE CONSISTENCIA DEL CIERRE"))
        else:
            print(f"  [omitida] No existe {f_sh}: ejecute eval_shocks en R")
        if cierres and f_ci:
            if os.path.exists(f_ci):
                for ch, t in cierres.items():
                    comparar(f"Cierres, shock {ch}", t, leer_tablas_r(f_ci, "cierre", f"CIERRES ALTERNATIVOS: choque {ch}"))
            else:
                print(f"  [omitida] No existe {f_ci}: ejecute eval_cierres en R")

    print(f"\nPruebas cumplidas: {sum(pruebas)} de {len(pruebas)}. Tablas en {os.path.abspath(a.salida)}")
    return 0 if all(pruebas) else 1


if __name__ == "__main__":
    sys.exit(main())
