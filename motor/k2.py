"""k2.py – regelsett K2 bar for bar, i samme rekkefølge som Pine-scriptet v1.1.2.

Per ticker: kjøpssignaler (40D og VCP), handler med exit, brudd uten nok volum
(følges 5 dager), pågående setups og status 0–5. Kjøp = close på bruddagen.
Exit = Low <= stopp (ut på min(åpning, stopp)), ellers close under SMA50.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from . import parametre as P
from . import vcp as vcpmod

STATUS = {0: "Ingen", 1: "Setup", 2: "Ferskt brudd", 3: "Over pivot, ikke signal",
          4: "Forlenget", 5: "Falt under pivot"}


def _grunn(vol_ok, likvid, trend, dybde_ok, ikke_hoy):
    if not vol_ok: return "mangler volum"
    if not likvid: return "lav likviditet"
    if not trend: return "trend template under 6"
    if not dybde_ok: return "basen for dyp"
    if not ikke_hoy: return "mer enn 3 % over pivot"
    return "ikke signal"


def _status(setup, b_bar, b_piv, svak_bar, svak_piv, i, close):
    svak_sist = svak_bar > b_bar
    bb = svak_bar if svak_sist else b_bar
    bp = svak_piv if svak_sist else b_piv
    d = i - bb if bb >= 0 else 10 ** 6
    if setup:
        return 1
    if d <= P.STATUS_D:
        if close < bp:
            return 5
        if d <= P.FERSK_D and close <= bp * (1 + P.OVER):
            return 3 if svak_sist else 2
        return 4
    return 0


class _Lv:
    """Sporing av ett brudd uten nok volum."""
    def __init__(self):
        self.aktiv = False; self.bar = -1; self.piv = math.nan; self.stop = math.nan
        self.snitt = math.nan; self.vr0 = math.nan; self.beste = math.nan; self.voldag = -1
        self.rad = None


def kjor(d: pd.DataFrame) -> dict:
    """d fra indikatorer.forbered(). Returnerer handler, lavvolumbrudd og nåstatus."""
    o = d["Open"].to_numpy(float); h = d["High"].to_numpy(float); l = d["Low"].to_numpy(float)
    c = d["Close"].to_numpy(float); v = d["Volume"].to_numpy(float)
    sma50 = d["SMA50"].to_numpy(float); vsn = d["Vsnitt50"].to_numpy(float)
    oms = d["Omsetning20"].to_numpy(float); tt = d["TT"].to_numpy()
    mot = d["Mot40"].to_numpy(float); lav40 = d["Lav40"].to_numpy(float)
    n = len(c)
    ok, ant, siste, piv, piv_i, vstop = vcpmod.per_dag(h, l)

    handler, lavvol = [], []
    pos = {"40D": None, "VCP": None}
    lv = {"40D": _Lv(), "VCP": _Lv()}
    krav = {"40D": P.VOLFAK40, "VCP": P.VOLFAK}
    b_bar = {"40D": -1, "VCP": -1}; b_piv = {"40D": math.nan, "VCP": math.nan}
    b_stop = {"40D": math.nan, "VCP": math.nan}
    s_bar = {"40D": -1, "VCP": -1}; s_piv = {"40D": math.nan, "VCP": math.nan}
    s_stop = {"40D": math.nan, "VCP": math.nan}; s_grunn = {"40D": "", "VCP": ""}

    for i in range(1, n):
        rvol = v[i] / vsn[i] if vsn[i] > 0 else math.nan
        har_rvol = not math.isnan(rvol)
        likvid = oms[i] >= P.MIN_OMS
        tt_ok = tt[i] >= P.MIN_TT

        # --- 40D ---
        m = mot[i]
        kryss40 = (not math.isnan(m)) and (not math.isnan(mot[i - 1])) and c[i] > m and c[i - 1] <= mot[i - 1]
        dybde = (m - lav40[i]) / m if kryss40 else math.nan
        filt40 = kryss40 and dybde <= P.DYBDE40 and tt_ok
        ikke_hoy40 = kryss40 and c[i] <= m * (1 + P.OVER)
        aapen40 = pos["40D"] is not None
        brudd40 = kryss40 and likvid and not aapen40 and filt40 and har_rvol and rvol >= P.VOLFAK40 and ikke_hoy40
        stop40 = max(lav40[i], c[i] * (1 - P.MAKS_STOP)) if kryss40 else math.nan
        svak40 = kryss40 and not brudd40 and not aapen40
        lv40_ny = (kryss40 and not brudd40 and not aapen40 and likvid and filt40 and ikke_hoy40
                   and har_rvol and rvol < P.VOLFAK40)

        # --- VCP (mot gårsdagens mønster) ---
        pp = piv[i - 1]
        klar_i_gaar = ok[i - 1] and (pp - c[i - 1]) / pp <= P.UNDER_MAKS
        kryssV = bool(klar_i_gaar and c[i] >= pp and c[i - 1] < pp)
        ikke_hoyV = kryssV and c[i] <= pp * (1 + P.OVER)
        aapenV = pos["VCP"] is not None
        bruddV = kryssV and har_rvol and rvol >= P.VOLFAK and tt_ok and likvid and not aapenV and ikke_hoyV
        stopV = max(vstop[i - 1], c[i] * (1 - P.MAKS_STOP)) if kryssV else math.nan
        svakV = kryssV and not bruddV and not aapenV
        lvV_ny = (kryssV and not bruddV and not aapenV and likvid and tt_ok and ikke_hoyV
                  and har_rvol and rvol < P.VOLFAK)

        if brudd40:
            b_bar["40D"], b_piv["40D"], b_stop["40D"] = i, m, stop40
        if svak40:
            s_bar["40D"], s_piv["40D"], s_stop["40D"] = i, m, stop40
            s_grunn["40D"] = _grunn(har_rvol and rvol >= P.VOLFAK40, likvid, tt_ok, dybde <= P.DYBDE40, ikke_hoy40)
        if bruddV:
            b_bar["VCP"], b_piv["VCP"], b_stop["VCP"] = i, pp, stopV
        if svakV:
            s_bar["VCP"], s_piv["VCP"], s_stop["VCP"] = i, pp, stopV
            s_grunn["VCP"] = _grunn(har_rvol and rvol >= P.VOLFAK, likvid, tt_ok, True, ikke_hoyV)

        # --- brudd uten nok volum: ett steg i sporingen, så eventuelt nytt ---
        for typ in ("40D", "VCP"):
            s = lv[typ]
            if s.aktiv and i > s.bar:
                dd = i - s.bar
                if dd > P.LV_DAGER or c[i] < s.piv:
                    s.aktiv = False
                else:
                    vr = v[i] / s.snitt if s.snitt > 0 else math.nan
                    if not math.isnan(vr):
                        s.beste = vr if math.isnan(s.beste) else max(s.beste, vr)
                        if s.voldag < 0 and vr >= krav[typ] and c[i] <= s.piv * (1 + P.OVER):
                            s.voldag = dd
                            s.rad["vol_i"] = i
                            s.rad["vol_vr"] = vr
        for typ, ny, pv, st in (("40D", lv40_ny, m, stop40), ("VCP", lvV_ny, pp, stopV)):
            if ny:
                s = lv[typ]
                s.aktiv, s.bar, s.piv, s.stop, s.snitt, s.vr0 = True, i, pv, st, vsn[i], rvol
                s.beste, s.voldag = math.nan, -1
                s.rad = {"type": typ, "i": i, "pivot": pv, "stopp": st, "vr0": rvol, "krav": krav[typ],
                         "vol_i": None, "vol_vr": None}
                lavvol.append(s.rad)
        if brudd40: lv["40D"].aktiv = False
        if bruddV: lv["VCP"].aktiv = False

        # --- exit, deretter nye kjøp ---
        for typ in ("40D", "VCP"):
            p = pos[typ]
            if p is not None and i > p["inn_i"]:
                hit = l[i] <= p["stopp"]
                if hit or c[i] < sma50[i]:
                    ut = min(o[i], p["stopp"]) if hit else c[i]
                    p.update(ut_i=i, ut=ut, grunn="stopp" if hit else "close < SMA50",
                             pct=ut / p["inn"] - 1, R=(ut - p["inn"]) / (p["inn"] - p["stopp"]))
                    pos[typ] = None
        if brudd40:
            p = {"type": "40D", "inn_i": i, "inn": c[i], "stopp": stop40, "pivot": m, "rvol": rvol,
                 "tt": int(tt[i]), "base": [i - P.LEN40, float(m), float(lav40[i])], "ut_i": None}
            pos["40D"] = p; handler.append(p)
        if bruddV:
            mo = vcpmod.moenster(h, l, i - 1)
            p = {"type": "VCP", "inn_i": i, "inn": c[i], "stopp": stopV, "pivot": pp, "rvol": rvol,
                 "tt": int(tt[i]), "pivot_i": int(piv_i[i - 1]),
                 "punkter": mo["punkter"] if mo else [], "dybder": mo["dybder"] if mo else [], "ut_i": None}
            pos["VCP"] = p; handler.append(p)

    # --- nåstatus (siste bar) ---
    i = n - 1
    likvid = bool(oms[i] >= P.MIN_OMS); tt_ok = bool(tt[i] >= P.MIN_TT)
    naa = {"likvid": likvid, "tt": int(tt[i])}
    vcp_ok = bool(ok[i])
    avst = (piv[i] - c[i]) / piv[i] if vcp_ok else math.nan
    vcp_setup = vcp_ok and avst <= P.UNDER_MAKS and c[i] < piv[i] and tt_ok and likvid
    vcp = None
    if vcp_ok:
        mo = vcpmod.moenster(h, l, i)
        stopp_naa = max(vstop[i], piv[i] * (1 - P.MAKS_STOP))
        vcp = {"pivot": float(piv[i]), "pivot_i": int(piv_i[i]), "stopp": float(stopp_naa),
               "avstand": float(avst), "antall": int(ant[i]), "siste": float(siste[i]),
               "punkter": mo["punkter"], "dybder": mo["dybder"],
               "setup": bool(vcp_setup and pos["VCP"] is None)}
    m = d["Mot40"].iloc[-1]
    # Pågående 40D-setup: motstand = forutgående 40 dagers topp, basen gjelder til og med i dag.
    lav_naa = d["Lav40Naa"].iloc[-1]
    setup40 = False; d40 = None
    if not math.isnan(m):
        dyb = (m - lav_naa) / m
        setup40 = bool(c[i] <= m and c[i] >= m * (1 - P.NAER40) and dyb <= P.DYBDE40 and tt_ok and likvid
                       and pos["40D"] is None)
        d40 = {"pivot": float(m), "stopp": float(max(lav_naa, m * (1 - P.MAKS_STOP))),
               "avstand": float((m - c[i]) / m), "dybde": float(dyb), "fra_i": i - P.LEN40, "setup": setup40}
    naa["vcp"] = vcp; naa["d40"] = d40
    naa["vcp_status"] = _status(vcp_setup, b_bar["VCP"], b_piv["VCP"], s_bar["VCP"], s_piv["VCP"], i, c[i])
    naa["d40_status"] = _status(setup40, b_bar["40D"], b_piv["40D"], s_bar["40D"], s_piv["40D"], i, c[i])
    for typ, key in (("VCP", "vcp"), ("40D", "d40")):
        svak_sist = s_bar[typ] > b_bar[typ]
        bb = s_bar[typ] if svak_sist else b_bar[typ]
        naa[key + "_brudd"] = None if bb < 0 else {
            "i": bb, "pivot": float(s_piv[typ] if svak_sist else b_piv[typ]),
            "stopp": float(s_stop[typ] if svak_sist else b_stop[typ]),
            "signal": not svak_sist, "grunn": s_grunn[typ] if svak_sist else ""}
    naa["lv"] = [dict(type=t, i=s.bar, pivot=float(s.piv), stopp=float(s.stop), vr0=float(s.vr0),
                      beste=None if math.isnan(s.beste) else float(s.beste), krav=krav[t],
                      voldag=s.voldag, dag=i - s.bar)
                 for t, s in lv.items() if s.aktiv]
    naa["aapne"] = [p for p in pos.values() if p is not None]
    return {"handler": handler, "lavvol": lavvol, "naa": naa}
