"""
IVA no deducible por producto y comprador, 2023, agregado a los 21 productos y 17
actividades de la SAM, a partir de los cuadros de oferta y utilizacion 111 x 181 del
Banco Central de Chile (2023_Cuadros_111x181.xlsx).

Los cuadros valoran la utilizacion a precio de usuario (productor + margen de comercio +
IVA no deducible) y a precio de productor. El IVA de cada celda se obtiene por diferencia:
  - demanda final : cuadro 6 (usuario) - cuadro 12 (productor) - cuadro 25 (margen)
  - uso intermedio: cuadro 5 (usuario) - cuadro 11 (productor) - cuadro 24 (margen)
La suma por producto coincide con la columna de IVA del cuadro 2. Incluye el impuesto
adicional a las bebidas (art. 42, DL 825), que los cuadros registran junto con el IVA.

Uso: python build_iva_comprador.py <cuadros_111x181.xlsx> <sam_17sect.csv> <salida.csv>
"""
import sys
import numpy as np
import pandas as pd
import openpyxl

f_cou, f_sam, f_out = sys.argv[1:4]
wb = openpyxl.load_workbook(f_cou, read_only=True, data_only=True)


def rng(a, b):
    return list(range(a, b + 1))


# Clasificaciones: las mismas de build_sam_desag.py
ACT = {
    "Act_Agri": rng(1, 12), "Act_Cobre": [15], "Act_Min_resto": [13, 14, 16, 17, 18],
    "Act_Beb_alc": rng(30, 32), "Act_Beb_noalc": [33], "Act_Tabaco": [34],
    "Act_Combustibles": [45],
    "Act_Manu_resto": [a for a in rng(19, 63) if a not in (30, 31, 32, 33, 34, 45)],
    "Act_elect_agua_gas": rng(64, 69), "Act_const": rng(70, 73),
    "Act_com_hot_rest": rng(74, 78), "Act_trans_comu_inf": rng(79, 93),
    "Act_int_fin": rng(94, 96), "Act_inmo_viv": rng(97, 98), "Act_serv_emp": rng(99, 103),
    "Act_serv_pers": rng(105, 111), "Act_adm_pub": [104],
}
APOYO_REP = [21, 36, 117, 118, 136, 178]
COMB_BEB_TAB = [59, 60, 61, 62, 63, 77, 78, 79, 80, 81]
PROD = {
    "prod_Agri": [p for p in rng(1, 26) if p not in APOYO_REP], "prod_Cobre": [30],
    "prod_Crudo": [28], "prod_Min_resto": [27, 29] + rng(31, 35),
    "prod_Beb_alc": rng(59, 61), "prod_Beb_noalc": [62], "prod_Tabaco": [63],
    "prod_Diesel": [77], "prod_Gasolinas": [78], "prod_Otros_comb": rng(79, 81),
    "prod_Manu_resto": [p for p in rng(37, 116) if p not in COMB_BEB_TAB],
    "prod_elect_agua_gas": rng(119, 124), "prod_const": rng(125, 131),
    "prod_com_hot_rest": rng(132, 135) + [137, 138], "prod_trans_comu_inf": rng(139, 156),
    "prod_int_fin": rng(157, 161), "prod_inmo_viv": rng(162, 163),
    "prod_serv_emp": rng(164, 170) + APOYO_REP, "prod_serv_pers": rng(172, 177) + [179, 180],
    "prod_adm_pub": [171], "prod_otros": [181],
}
assert sorted(sum(ACT.values(), [])) == rng(1, 111)
assert sorted(sum(PROD.values(), [])) == rng(1, 181)


def num(x):
    return float(x) if isinstance(x, (int, float)) else 0.0


def intermedio(hoja):
    rows = list(wb[hoja].iter_rows(values_only=True))
    cols = [j for j, v in enumerate(rows[10]) if isinstance(v, (int, float)) and 1 <= v <= 111]
    assert [int(rows[10][j]) for j in cols] == rng(1, 111)
    d = {int(r[1]): [num(r[j]) for j in cols] for r in rows[11:] if isinstance(r[1], (int, float))}
    return pd.DataFrame.from_dict(d, orient="index", columns=rng(1, 111)).sort_index()


FIN = ["intermedio", "hogares", "ipsfl", "gobierno", "inversion", "var_exis", "exportaciones"]


def final(hoja):
    rows = list(wb[hoja].iter_rows(values_only=True))
    d = {int(r[1]): [num(x) for x in r[3:10]] for r in rows[11:] if isinstance(r[1], (int, float))}
    return pd.DataFrame.from_dict(d, orient="index", columns=FIN).sort_index()


iva_int = intermedio("5") - intermedio("11") - intermedio("24")
iva_fin = final("6") - final("12") - final("25")
iva_tot = pd.Series({int(r[1]): num(r[9]) for r in wb["2"].iter_rows(min_row=12, values_only=True)
                     if isinstance(r[1], (int, float))}).sort_index()
assert len(iva_int) == len(iva_fin) == len(iva_tot) == 181

# Controles a 181 productos: suma por comprador = cuadro 2; existencias y exportaciones sin IVA
assert (iva_int.sum(axis=1) - iva_fin["intermedio"]).abs().max() < 1e-6
assert (iva_int.sum(axis=1) + iva_fin[FIN[1:]].sum(axis=1) - iva_tot).abs().max() < 1e-6
assert iva_fin[["var_exis", "exportaciones"]].abs().to_numpy().max() < 1e-6

pmap = {c: k for k, v in PROD.items() for c in v}
amap = {c: k for k, v in ACT.items() for c in v}
fp = iva_fin.groupby(pmap).sum().loc[list(PROD)]
ip = iva_int.T.groupby(amap).sum().T.groupby(pmap).sum().loc[list(PROD), list(ACT)]

out = pd.DataFrame(index=pd.Index(list(PROD), name="producto"))
out["hogares"] = fp["hogares"] + fp["ipsfl"]      # la SAM incluye las IPSFL en Hogares
out["gobierno"] = fp["gobierno"]
out["inversion"] = fp["inversion"]
out = out.join(ip)
out = out.where(out.abs() > 5e-7, 0.0)
assert out.to_numpy().min() >= 0

# Control contra la fila IVA de la SAM; el residuo de redondeo (6 decimales) se ajusta en
# el comprador con mayor monto, de modo que cada producto sume la fila de la SAM.
sam = pd.read_csv(f_sam, index_col=0, encoding="utf-8-sig")
fila = sam.loc["IVA", list(PROD)].astype(float)
dif = fila - out.sum(axis=1)
assert dif.abs().max() < 1e-4, dif[dif.abs() > 1e-4]
for p in out.index:
    if out.loc[p].sum() > 0:
        out.loc[p, out.loc[p].idxmax()] += dif[p]
out["total"] = out.sum(axis=1)
out.to_csv(f_out, float_format="%.9f")

ult = out.sum()
print(f"IVA total {ult['total']:.1f}: hogares {ult['hogares']:.1f}, gobierno {ult['gobierno']:.1f}, "
      f"inversion {ult['inversion']:.1f}, intermedio {ult[list(ACT)].sum():.1f}")
print("IVA no recuperado por actividad:")
print(ult[list(ACT)].round(1).to_string())
