"""
Calibracion del modelo de 17 sectores desde la SAM.

Reescribe en Python la logica de gecon_chile_17_sect_23.Rmd. Lee la SAM, los margenes, las elasticidades y los conjuntos desde el
mismo YAML que usa R. Si la calibracion cambia en los .Rmd, debe cambiarse tambien aqui.

especificacion del IVA:
  "unica"       : .gcn con t_iva y t_iva_int por producto (modelo con una tasa por producto)
  "por_comprador": .gcn con t_iva_h, t_iva_g, t_iva_i y t_iva_int por producto y actividad;
                   la asignacion se toma de iva$asignacion del YAML
"""
import os
from types import SimpleNamespace

import numpy as np
import pandas as pd
import yaml
from scipy.optimize import brentq


def leer_config(ruta_yaml):
    with open(ruta_yaml, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_dir"] = os.path.dirname(os.path.abspath(ruta_yaml))   # rutas relativas al YAML
    return cfg


def ruta(cfg, clave):
    r = cfg["archivos"].get(clave)
    return os.path.normpath(os.path.join(cfg["_dir"], r)) if r else None


def _div(a, b, piso=1e-9):
    """a / b, con cero donde b es nulo."""
    return (a / b.where(b.abs() > piso)).fillna(0.0)


def _tau_especifico(T, A, B, p, rho, paga_intermedio):
    """Especifico por unidad (tau_e) y fraccion que paga el uso intermedio (kappa_e)."""
    if not paga_intermedio:
        return p * T / (A - T), 0.0
    resolver = lambda k: brentq(lambda t: t * A / (p + t) + k * t * B / (p + k * t) - T,
                                0, 1e6 * p, xtol=1e-15, rtol=1e-14)
    kap = 1.0
    for _ in range(500):
        tau = resolver(kap)
        fd, xi = A / (p + tau), B / (p + kap * tau)
        nuevo = 1 - rho * (fd + xi) / xi
        if abs(nuevo - kap) < 1e-13:
            break
        kap = nuevo
    return resolver(kap), kap


def calibrar(cfg, especificacion):
    cs, cj, el, cm = cfg["cuentas_sam"], cfg["conjuntos_gcn"], cfg["elasticidades"], cfg["cierre_macro"]
    sam = pd.read_csv(ruta(cfg, "sam"), index_col=0, encoding="utf-8-sig").fillna(0.0)
    sam.index, sam.columns = sam.index.str.strip(), sam.columns.str.strip()
    mg = pd.read_csv(ruta(cfg, "margenes"), index_col=0, encoding="utf-8-sig")

    # ------------------------------------------------------------ nombres y conjuntos
    sn, pn = [s["id"] for s in cfg["sectores"]], cfg["productos"]
    lab = cs["factores"]["trabajo"]
    cap = cs["factores"]["capital"]
    hog, emp, gob, row = (cs["instituciones"][k] for k in ("hogares", "empresas", "gobierno", "resto_mundo"))
    si, ve = cs["ahorro_inversion"]["ahorro_inversion"], cs["ahorro_inversion"]["variacion_existencias"]
    im = cs["impuestos"]
    SA, SB, Pdom, PNC = (cj[k]["incluir"] for k in ("SA", "SB", "Pdom", "PNC"))
    Pcon = [p for p in pn if p not in cj["Pcon"]["excluir_manual"]]
    Pexp = [p for p in pn if p not in cj["P_Exp"]["excluir_manual"]]
    Parm = [p for p in Pdom if p not in cj["Pdom_arm"]["excluir_manual"]]
    Pcomb, tab = cj["Pcomb"]["incluir"], cfg["utilidad_hogares"]["nido_unitario"]
    Presto = [p for p in Pcon if p not in Pcomb + [tab]]
    const = cfg["tratamiento_ceros_estructurales"]["producto_construccion"]
    Pnc = [p for p in pn if p != const]
    otros, adm = "prod_otros", "prod_adm_pub"        # bloques propios en el .gcn

    # ------------------------------------------------------------ flujos de la SAM
    X = sam.loc[pn, sn].copy()
    make = sam.loc[sn, pn].T
    mg_act = sam.loc[sn, cs["margen"]]
    mc = cfg["margen_comercio"]
    col = lambda c: mg[c].sum(axis=1).reindex(pn).fillna(0.0)
    MF, MI, ME = col(mc["columnas_demanda_final"]), col([mc["columna_intermedio"]]), col([mc["columna_exportaciones"]])
    # Construccion intermedia de los sectores SA: se traslada a inversion y capital
    traslado = X.loc[const, SA].copy()
    X.loc[const, SA] = 0.0
    C, G, I, V = sam.loc[pn, hog], sam.loc[pn, gob], sam.loc[pn, si].copy(), sam.loc[pn, ve]
    I[const] += traslado.sum()
    M, E = sam.loc[row, pn], sam.loc[pn, row]
    IVA, Ar, Te = sam.loc[im["iva"], pn], sam.loc[im["arancel"], pn], sam.loc[im["impuestos_especificos"], pn]
    Xs, FD = X.sum(axis=1), C + G + I
    V_s = make.sum() + mg_act                         # produccion de cada actividad

    # ------------------------------------------------------------ IVA e impuesto adicional
    tope = cfg["iva"]["tasa_max_demanda_final"]
    adic = pd.Series([p in cfg["impuesto_adicional"]["productos"] for p in pn], pn)
    asignacion = "regla_tope" if especificacion == "unica" else cfg["iva"].get("asignacion", "por_comprador")
    if asignacion == "regla_tope":
        fd = np.minimum(IVA, FD.clip(lower=0) * tope / (1 + tope))
        ad = pd.Series(0.0, pn)
        base = FD - IVA
        t_tot = _div(IVA, base)
        fd[adic] = (np.minimum(t_tot, tope) * base)[adic]
        ad[adic] = ((t_tot - tope).clip(lower=0) * base)[adic]
        t_com, t_ad = _div(fd, FD - fd - ad), _div(ad, FD - fd - ad)
        th, tg, ti = t_com.copy(), t_com.copy(), t_com.copy()
        iH, iG, iI = (Y * t_com / (1 + t_com + t_ad) for Y in (C, G, I))
        iX = X.mul(_div(IVA - fd - ad, Xs), axis=0)
    elif asignacion == "por_comprador":
        t = pd.read_csv(ruta(cfg, "iva_comprador"), index_col=0, encoding="utf-8-sig").loc[pn]
        if (t[["hogares", "gobierno", "inversion"] + sn].sum(axis=1) - IVA).abs().max() > 1e-3:
            raise ValueError("iva_comprador no coincide con la fila IVA de la SAM")
        iH, iG, iI, iX = t["hogares"].copy(), t["gobierno"], t["inversion"].copy(), t[sn].copy()
        iI[const] += iX.loc[const, SA].sum()
        iX.loc[const, SA] = 0.0
        ad = pd.Series(0.0, pn)
        base = C - iH
        ad[adic] = ((_div(iH, base) - tope).clip(lower=0) * base)[adic]
        iH = iH - ad
        fd = iH + iG + iI
        th, tg, ti, t_ad = _div(iH, C - iH - ad), _div(iG, G - iG), _div(iI, I - iI), _div(ad, C - iH - ad)
    else:
        raise ValueError(f"iva$asignacion no reconocida: {asignacion}")
    for z in (th, tg, ti, t_ad):
        z[otros] = 0.0
    ii = iX.sum(axis=1)                               # IVA del uso intermedio por producto

    # ------------------------------------------------------------ factores e instituciones
    piso = cfg["opciones_datos"]["piso_actividad"]
    K = sam.loc[cap, sn].copy()
    K[SA] += traslado
    K, L = K.clip(lower=piso), sam.loc[lab, sn].clip(lower=piso)
    Kh, Kf, Kg = sam.loc[hog, cap], sam.loc[emp, cap], sam.loc[gob, cap] + traslado.sum()
    rev = V_s.copy()
    tps, tes = sam.loc[im["impuesto_produccion"], sn] / rev, sam.loc[im["impuestos_especificos"], sn] / rev
    net = rev * (1 - tps - tes)
    ctas = [c for c in sam.columns if c != "Total"]
    INGG, INGF, BT = sam.loc[gob, ctas].sum() + traslado.sum(), sam.loc[emp, ctas].sum(), sam.loc[hog, ctas].sum()
    FT, PT, TRG = sam.loc[im["impuesto_directo"], emp], sam.loc[im["impuesto_directo"], hog], sam.loc[hog, gob]
    fit, pit = FT / Kf, PT / (BT - TRG)
    sw_dist = 1.0 if cfg["sector_externo"]["distribucion_neta_idpc"] else 0.0
    YR, RF, RH = sam.loc[emp, row], sam.loc[row, emp], sam.loc[row, hog]
    TIA = sam.loc[im["impuesto_adicional"], row]
    BF, INC = INGF - sw_dist * FT, BT - PT
    cont, pres = im["contribuciones_sociales"], im["prestaciones_sociales"]
    CS, PS = sam.loc[cont, hog], sam.loc[hog, pres]
    frac_cs = lambda inst: sam.loc[inst, cont] / CS if abs(CS) > 1e-9 else 0.0
    ps_f, ps_g = sam.loc[pres, emp] / INGF, sam.loc[pres, gob] / INGG
    TREMP, TRFG = sam.loc[hog, emp], sam.loc[gob, emp]
    TADIC = ad.sum()
    VAT = IVA.sum() - TADIC
    TPROD = sam.loc[im["impuesto_produccion"], sn].sum()
    SAV = INC - C[Pcon].sum() - CS - RH
    SAVf = INGF - TREMP - TRFG - RF - INGF * ps_f - FT
    SAVg = INGG - G.sum() - TRG - INGG * ps_g
    INV = I.sum() + V.sum()
    SAVx = INV - SAV - SAVf - SAVg

    # ------------------------------------------------------------ comercio exterior
    sq, st = el["armington_sigma_q"], el["cet_sigma_t"]
    rq, rt = (sq - 1) / sq, (st + 1) / st
    tar = Ar / M.clip(lower=cfg["opciones_datos"]["piso_importaciones"])
    Z, Ep = make.sum(axis=1), E - ME                  # exportaciones a valor productor
    Ev, Mv = Ep.clip(lower=1e-5), M.clip(lower=1e-5)
    pwe = (E / Ep.where(Ep > 1e-9)).fillna(1.0)
    mu_e = (ME / Ev).where(Ep > 1e-9, 0.0)
    DS = (Z - Ep).clip(lower=1.0)
    DS[otros] = 0.0
    r = (DS / Ev) ** (1 / st)
    gamma_e = (r / (1 + r)).clip(1e-12, 1 - 1e-12)
    pm = 1 + tar
    r = pm * (Mv / DS.clip(lower=1e-6)) ** (1 / sq)
    delta_m = (r / (1 + r)).clip(1e-12, 1 - 1e-12)
    Q = FD - fd - ad + V + Xs - ii - Te - MF - MI
    Q[otros] = Mv[otros]
    p, pz = (DS + pm * Mv) / Q.clip(lower=1e-6), (DS + Ev) / Z.clip(lower=1e-6)
    p[otros] = pz[otros] = pm[otros]
    p[adm] = DS[adm] / Q[adm]
    at = (Z / pz) / (gamma_e * Ev ** rt + (1 - gamma_e) * DS ** rt) ** (1 / rt)
    aq = (Q / p) / (delta_m * Mv ** rq + (1 - delta_m) * DS ** rq) ** (1 / rq)

    # ------------------------------------------------------------ especificos, margen y precios
    A, B = FD - fd - ad - MF, Xs - ii - MI
    tau, kap = pd.Series(0.0, pn), pd.Series(0.0, pn)
    te_int, rho = cfg["tesp"]["productos_uso_intermedio"], cfg["tesp"]["recuperacion_uso_intermedio"]
    for q in pn:
        if Te[q] > 1e-9:
            tau[q], kap[q] = _tau_especifico(Te[q], A[q], B[q], p[q], rho.get(q, 0.0), q in te_int)
    FD_f = (A / (p + tau)).where(A > 1e-12, 0.0)
    XI_f = (B / (p + kap * tau)).where(B > 1e-12, 0.0)
    mu_f, mu_i = _div(MF, FD_f, 1e-12), _div(MI, XI_f, 1e-12)
    pf, pbint = p + mu_f + tau, p + mu_i              # precios sin IVA: demanda final e insumos
    pq, pqg, pqi = pf * (1 + th + t_ad), pf * (1 + tg), pf * (1 + ti)
    pint = pbint + kap * tau
    X_f = (X - iX).div(pint, axis=0)
    t_int = (iX / X_f.mul(pbint, axis=0).where(X_f > 1e-12)).fillna(0.0)

    # ------------------------------------------------------------ consumo y produccion
    D, Gf, If = C / pq, G / pqg, I / pqi
    gasto = C[Pcon]
    Ec = gasto.sum()
    ms, mm = make / V_s, mg_act / V_s
    Vf = V_s / (ms.mul(pz, axis=0).sum() + mm)
    io = X_f / Vf
    va = net - X.sum()
    bk, bl = K / va, L / va
    gam = Vf / (K ** bk * (L ** bl).prod())
    Z0 = (Z / pz).clip(lower=1e-6)
    u_b = pd.Series(cm["tasa_desempleo_base"])[lab]
    phi, psi, eps = el["wage_curve_phi"], el["capital_curve_psi"], el["participacion_epsilon"]
    KD, uk = K.sum(), cm["utilizacion_capital_base"]
    Lt, Lh, Lo = L.sum(axis=1), sam.loc[hog, lab], sam.loc[row, lab]
    cpi = cm["valor_numerario"]
    uno = lambda v, ix: pd.Series(float(v), ix)

    # ------------------------------------------------------------ parametros del .gcn
    par = {}

    def P1(nombre, v, ix):
        par.update({f"{nombre}__{i}": float(v[i]) for i in ix})

    def P2(nombre, v, filas, cols):
        par.update({f"{nombre}__{i}__{j}": float(v.loc[i, j]) for i in filas for j in cols})

    par.update(
        omega=el["utilidad_hogares_omega"], sigma_sup=el["utilidad_sigma_superior"],
        sigma_comb=el["utilidad_sigma_combustibles"], u_bar=Ec, th_tab=gasto[tab] / Ec,
        th_comb=gasto[Pcomb].sum() / Ec, th_resto=gasto[Presto].sum() / Ec,
        sigma_q=sq, sigma_t=st, k_total_data=KD / uk, par_k_h=Kh / KD, par_k_f=Kf / KD, par_k_g=Kg / KD,
        psi=psi, pk_pot_calib=uk ** -psi, por_cont=CS / INC, por_sav=SAV / INC, por_rem=RH / INC,
        trgov_data=TRG, por_tremp=TREMP / BF, por_tr_f_g=TRFG / BF, por_rowf=RF / BF, sw_dist=sw_dist,
        yrowf_data=YR, t_ia=TIA / RF, por_cont_soc_f=frac_cs(emp), por_cont_soc_g=frac_cs(gob),
        por_pres_soc_f=ps_f, por_pres_soc_g=ps_g, pit=pit, fit=fit, pit_base=pit, fit_base=fit,
        fact_row_in_k_data=0.0, fact_row_in_l_data=0.0, SAVext_target=SAVx, cpi_den=Ec, cpi_num=cpi,
        sw_joh=0.0, sw_g=0.0, sw_tr=0.0, SAVg_target=SAVg, ex_otros_data=E[otros])
    for n, v, ix in (
            ("l_total_data", Lt, lab), ("l_force_data", Lt / (1 - u_b), lab), ("phi", uno(phi, lab), lab),
            ("epsilon", uno(eps, lab), lab), ("w_pot_calib", (1 - u_b) ** (-phi), lab), ("par_l_h", Lh / Lt, lab),
            ("par_l_row", sam.loc[lab, row] / Lt, lab), ("par_l_out", Lo / Lt, lab),
            ("th", gasto[Pcomb] / gasto[Pcomb].sum(), Pcomb), ("th", gasto[Presto] / gasto[Presto].sum(), Presto),
            ("cpi_q", D, Pcon), ("dst", D, Pcon), ("dst_nc", uno(1e-6, PNC), PNC),
            ("gamma_e", gamma_e, Pexp), ("at", at, Pexp), ("Z0", Z0, Pexp), ("delta_m", delta_m, Parm), ("aq", aq, Parm),
            ("t_adic", t_ad, Pdom), ("tar_rate", tar, pn), ("pworlde", pwe, pn), ("pworldm", uno(1, pn), pn),
            ("tps", tps, sn), ("tes", tes, sn), ("vst", Vf, sn), ("gg_market_data_p", Gf, pn), ("I_data", If, pn),
            ("vexist", V / p, pn), ("tau_e", tau, Pdom), ("kappa_e", kap, Pdom), ("mu_i", mu_i, Pdom),
            ("mu_f", mu_f, Pdom), ("mu_e", mu_e, Pexp), ("mshare_mg", mm, sn), ("gamma", gam, sn), ("betak", bk, sn)):
        P1(n, v, ix)
    P2("make_share", ms, Pdom, sn)
    P2("betal", bl.T, sn, lab)
    for filas, cols in ((Pnc, SA), (pn, SB)):         # mismas combinaciones que el .gcn
        P2("io", io, filas, cols)
        if especificacion == "por_comprador":
            P2("t_iva_int", t_int, filas, cols)

    # ------------------------------------------------------------ valores iniciales (SAM)
    var = {}

    def V1(nombre, v, ix):
        var.update({f"{nombre}__{i}": float(v[i]) for i in ix})

    def V2(nombre, v, filas, cols):
        var.update({f"{nombre}__{i}__{j}": float(v.loc[i, j]) for i in filas for j in cols})

    if especificacion == "unica":
        t_med = t_int.max(axis=1)                     # tasa comun a todas las actividades
        P1("t_iva", th, Pdom)
        P1("t_iva_int", t_med, Pdom)
        V1("pint", pbint * (1 + t_med) + kap * tau, pn)
    else:
        for n, v in (("t_iva_h", th), ("t_iva_g", tg), ("t_iva_i", ti)):
            P1(n, v, Pdom)
        for n, v, ix in (("pint", pint, pn), ("pbint", pbint, pn), ("pqg", pqg, pn), ("pqi", pqi, pn),
                         ("VAT_s", iX.sum(), sn), ("VAT_int_p", ii, Pdom)):
            V1(n, v, ix)
        var.update(VAT_hog=iH.sum(), VAT_gob=iG.sum(), VAT_inv=iI.sum(), VAT_int=ii.sum())
    var.update(
        INGF=INGF, INGG=INGG, FIRMTAX=FT, PITAX=PT, TREMP=TREMP, TRGOV=TRG, PSh=PS, INC=INC, BTINC=BT, SAV=SAV,
        CS=CS, SAVf=SAVf, SAVg=SAVg, SAVext=SAVx, YROWF=YR, BASEF=BF, TRFG=TRFG, ROWF=RF, TIA=TIA, REMH=RH,
        LROWP=Lo.sum(), RNROW=RF + Lo.sum() + RH - TIA - YR, NOM_I_BASE=I.sum(), TOTAL_INVEST=INV, inv_adj=1.0,
        CPI=cpi, s_adj=1.0, g_adj=1.0, tr_adj=1.0, VAT=VAT, TADIC=TADIC, TPROD=TPROD, TESP=Te.sum(),
        TARANCEL=Ar.sum(), Tax=VAT + TADIC + PT + FT + TPROD + Te.sum() + Ar.sum() + TIA,
        pk=1.0, exr=1.0, Kh=Kh, Kf=Kf, Kg=Kg, KD=KD, u_k=uk, pmg=1.0, QMG=mg_act.sum(), U=Ec)
    M0, Qf, D0 = Mv.copy(), Q / p, D.copy()
    M0[adm], Qf[adm], D0[PNC] = 0.0, DS[adm], 1e-6
    for n, v, ix in (
            ("w", uno(1, lab), lab), ("Lh", Lh, lab), ("LD", Lt, lab), ("LFORCE", Lt / (1 - u_b), lab),
            ("u_rate", u_b, lab), ("pi", uno(0, sn), sn), ("p", p, pn), ("pd", uno(1, pn), pn), ("pz", pz, pn),
            ("pe", uno(1, pn), pn), ("pm", pm, pn), ("Z", Z / pz, pn), ("DS", DS, pn), ("EX", Ev, pn), ("M", M0, pn),
            ("Q", Qf, pn), ("DD", DS, pn), ("PI_CET", uno(0, pn), pn), ("PI_ARM", uno(0, pn), pn),
            ("TD_Dom", Qf, Pdom), ("FD", D + Gf + If, Pdom), ("XI", X_f.sum(axis=1), Pdom), ("pq", pq, pn),
            ("D", D0, pn), ("V", Vf, sn), ("revenue", rev, sn), ("net_revenue", net, sn), ("K", K, sn),
            ("va_nom", va, sn), ("VAT_p", fd + ii, pn), ("TADIC_p", ad, Pdom), ("TESP_p", Te, Pdom),
            ("Arancel_p", Ar, pn)):
        V1(n, v, ix)
    V2("L", L.T, sn, lab)
    V2("Yap", ms * Vf, Pdom, sn)
    V2("X", X_f, Pnc, SA)
    V2("X", X_f, pn, SB)

    return SimpleNamespace(par=par, inicial=var, asignacion=asignacion, especificacion=especificacion,
                           actividades=sn, productos=pn, pdom=Pdom, trabajo=lab)
