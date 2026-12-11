"""
PIB y descomposicion fiscal: mismas definiciones que calculo_pib y eval_shocks en R.

dR = efecto tasa + efecto base + efecto precio, con la descomposicion de Shapley de
R = suma(tau * P * Q) (Shapley, 1953; Sun, 1998).
"""
import numpy as np


def decomp3(tau_b, tau_s, p_b, p_s, q_b, q_s):
    """Efectos tasa, base y precio de la variacion de suma(tau * P * Q)."""
    tau_b, tau_s, p_b, p_s, q_b, q_s = (np.asarray(v, dtype=float) for v in (tau_b, tau_s, p_b, p_s, q_b, q_s))
    dt, dp, dq = tau_s - tau_b, p_s - p_b, q_s - q_b
    t, p, q = (tau_b + tau_s) / 2, (p_b + p_s) / 2, (q_b + q_s) / 2
    return np.array([np.sum(dt * (p * q + dp * dq / 12)),
                     np.sum(dq * (t * p + dt * dp / 12)),
                     np.sum(dp * (t * q + dt * dq / 12))])


def _g(d, nombre, ix):
    return np.array([d[f"{nombre}__{i}"] for i in ix])


def pib_gasto(c, par, cant, precios):
    """PIB por el gasto: cantidades de 'cant' a precios de 'precios' (nominal si coinciden)."""
    pn = c.productos
    por_comprador = c.especificacion == "por_comprador"
    q_g, q_i = ("pqg", "pqi") if por_comprador else ("pq", "pq")
    r = dict(
        C=_g(cant, "D", pn) @ _g(precios, "pq", pn),
        G=_g(par, "gg_market_data_p", pn) @ _g(precios, q_g, pn) * cant["g_adj"],
        I=_g(par, "I_data", pn) @ _g(precios, q_i, pn) * cant["inv_adj"],
        V=_g(par, "vexist", pn) @ _g(precios, "p", pn),
        X=_g(cant, "EX", pn) @ _g(par, "pworlde", pn) * precios["exr"],
        M=_g(cant, "M", pn) @ _g(par, "pworldm", pn) * precios["exr"])
    r["PIB"] = r["C"] + r["G"] + r["I"] + r["V"] + r["X"] - r["M"]
    return r


def iva_por_comprador(c, pb, ps, b, s):
    """Descomposicion del IVA por comprador (solo en la especificacion por comprador)."""
    pd_ = c.pdom
    pf = lambda p, v: _g(v, "p", pd_) + _g(p, "mu_f", pd_) * v["pmg"] + _g(p, "tau_e", pd_) * v["CPI"]
    cant = {"hogares": ("t_iva_h", lambda p, v: _g(v, "D", pd_)),
            "gobierno": ("t_iva_g", lambda p, v: _g(p, "gg_market_data_p", pd_) * v["g_adj"]),
            "inversion": ("t_iva_i", lambda p, v: _g(p, "I_data", pd_) * v["inv_adj"])}
    out = {k: decomp3(_g(pb, t, pd_), _g(ps, t, pd_), pf(pb, b), pf(ps, s), q(pb, b), q(ps, s))
           for k, (t, q) in cant.items()}
    celdas = [k[len("t_iva_int__"):] for k in pb if k.startswith("t_iva_int__")]
    prods = [k.split("__")[0] for k in celdas]
    out["intermedio"] = decomp3(_g(pb, "t_iva_int", celdas), _g(ps, "t_iva_int", celdas),
                                _g(b, "pbint", prods), _g(s, "pbint", prods), _g(b, "X", celdas), _g(s, "X", celdas))
    return out


def decomposicion(c, pb, ps, b, s):
    pd_, pn, sn, lab = c.pdom, c.productos, c.actividades, c.trabajo
    pf = lambda p, v: _g(v, "p", pd_) + _g(p, "mu_f", pd_) * v["pmg"] + _g(p, "tau_e", pd_) * v["CPI"]
    d = {}
    if c.especificacion == "por_comprador":
        d["VAT"] = sum(iva_por_comprador(c, pb, ps, b, s).values())
    else:
        pi = lambda p, v: _g(v, "p", pd_) + _g(p, "mu_i", pd_) * v["pmg"]
        d["VAT"] = (decomp3(_g(pb, "t_iva", pd_), _g(ps, "t_iva", pd_), pf(pb, b), pf(ps, s),
                            _g(b, "FD", pd_), _g(s, "FD", pd_)) +
                    decomp3(_g(pb, "t_iva_int", pd_), _g(ps, "t_iva_int", pd_), pi(pb, b), pi(ps, s),
                            _g(b, "XI", pd_), _g(s, "XI", pd_)))
    d["TADIC"] = decomp3(_g(pb, "t_adic", pd_), _g(ps, "t_adic", pd_), pf(pb, b), pf(ps, s),
                         _g(b, "D", pd_), _g(s, "D", pd_))
    d["FIRMTAX"] = decomp3(pb["fit"], ps["fit"], b["pk"], s["pk"], b["Kf"], s["Kf"])
    d["PITAX"] = (decomp3(pb["pit"], ps["pit"], b["pk"], s["pk"], b["Kh"], s["Kh"]) +
                  decomp3(pb["pit"], ps["pit"], _g(b, "w", lab), _g(s, "w", lab), _g(b, "Lh", lab), _g(s, "Lh", lab)) +
                  decomp3(pb["pit"], ps["pit"], 1, 1, b["TREMP"] + b["PSh"], s["TREMP"] + s["PSh"]))
    tps, pz_b, pz_s = _g(pb, "tps", sn), _g(b, "pz", pn).mean(), _g(s, "pz", pn).mean()
    d["TPROD"] = decomp3(tps, tps, pz_b, pz_s, _g(b, "revenue", sn) / pz_b, _g(s, "revenue", sn) / pz_s)
    q_e = lambda v: _g(v, "FD", pd_) + _g(pb, "kappa_e", pd_) * _g(v, "XI", pd_)
    d["TESP"] = decomp3(_g(pb, "tau_e", pd_), _g(ps, "tau_e", pd_), b["CPI"], s["CPI"], q_e(b), q_e(s))
    tar = _g(pb, "tar_rate", pn) * _g(pb, "pworldm", pn)
    d["TARANCEL"] = decomp3(tar, tar, b["exr"], s["exr"], _g(b, "M", pn), _g(s, "M", pn))
    d["TIA"] = decomp3(pb["t_ia"], ps["t_ia"], 1, 1, b["ROWF"], s["ROWF"])
    return d


def indicadores(c, pb, ps, b, s, propios):
    """Fila con los mismos nombres de columna que las tablas de R (pp del PIB base y %)."""
    d = decomposicion(c, pb, ps, b, s)
    n0, n1, r1 = pib_gasto(c, pb, b, b), pib_gasto(c, ps, s, s), pib_gasto(c, ps, s, b)
    pp = lambda x: 100 * x / n0["PIB"]
    tasa, base, precio = pp(sum(d.values()))
    base_propia = pp(sum(d[k][1] for k in propios))
    dtax = pp(s["Tax"] - b["Tax"])
    brecha = lambda v, n: v["SAVext"] - (n["M"] - n["X"] + v["RNROW"])
    fila = dict(dPIB_real=100 * (r1["PIB"] / n0["PIB"] - 1), dI_real=100 * (r1["I"] / n0["I"] - 1),
                dC_real=100 * (r1["C"] / n0["C"] - 1), dG_real=100 * (r1["G"] / n0["G"] - 1),
                dTax_pp=dtax, ef_tasa_pp=tasa, ef_base_pp=base, ef_precio_pp=precio,
                pct_erosion=-100 * (base + precio) / tasa, pct_base=-100 * base / tasa, pct_precio=-100 * precio / tasa,
                pct_base_otros=100 * (base - base_propia) / base, resid_pp=dtax - tasa - base - precio,
                d_brecha_BdP=brecha(s, n1) - brecha(b, n0))
    fila.update({f"d{k}_pp": pp(s[k] - b[k]) for k in d})
    if c.especificacion == "por_comprador":
        fila.update({f"d{k}_pp": pp(s[k] - b[k]) for k in ("VAT_hog", "VAT_gob", "VAT_inv", "VAT_int")})
    return fila
