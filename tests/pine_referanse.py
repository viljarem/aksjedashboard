"""Regelsett K2 skrevet linje for linje etter Pine-scriptet breakout_40d_vcp.pine v1.1.2.

Brukes bare i testene, som fasit for motor/. Koden følger Pine bevisst, også der
det ville vært enklere å skrive det annerledes:

- Ett pass bar for bar, med `var`-tilstand og `x[1]` for gårsdagens verdi.
- `ta.sma(x, n)` og `ta.highest/lowest(x, n)` er `na` til det finnes n barer.
- Sammenligninger med `na` er usanne, `nz(na)` er 0.
- Svingpunktene legges til en og en når de blir bekreftet (bar_index - svingV),
  og VCP-serien bygges på nytt hver dag fra punktene innenfor vinduet.

Bare historisk (lukket bar) er tatt med: live-projisering av volum og alt som bare
tegner (linjer, etiketter, tabell) er utelatt, siden det ikke endrer signalene.
"""
from __future__ import annotations
import math

# Konstantene fra Pine-scriptet, skrevet av her med vilje (ikke importert fra
# motor/parametre.py), så testen også fanger at parametre.py har drevet fra Pine.
LEN40 = 40
VOLFAK40 = 3.0
DYBDE40_PCT = 20.0
OVER_PCT = 3.0
NAER40_PCT = 5.0
VCP_LOOK = 120
SVING_V = 5
STOY_PCT = 3.0
TOL_F = 1.15
MIN_K = 2
MAKS_K = 6
SISTE_MAKS = 10.0
UNDER_MAKS = 12.0
MIN_TT = 6
VOLFAK = 1.4
MIN_OMS = 500000
MAKS_STOP = 7.0
FERSK_D = 5
STATUS_D = 20
LV_DAGER = 5

na = math.nan


def isna(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def nz(x):
    return 0.0 if isna(x) else x


def pmax(a, b):
    """Pine math.max: na hvis ett av argumentene er na."""
    return na if isna(a) or isna(b) else max(a, b)


class Serie(list):
    """Liste med Pine-oppslag: s[k] fra slutten, na utenfor historikken."""
    def bak(self, k: int = 0):
        return self[-1 - k] if k < len(self) else na


def sma(x: list, n: int):
    if len(x) < n:
        return na
    w = x[-n:]
    if any(isna(v) for v in w):
        return na
    return sum(w) / n


def highest(x: list, n: int):
    return na if len(x) < n else max(x[-n:])


def lowest(x: list, n: int):
    return na if len(x) < n else min(x[-n:])


def svak_grunn(vol_bra, likv, trend, dybde_bra, ikke_for_hoy):
    if not vol_bra: return "mangler volum"
    if not likv: return "lav likviditet"
    if not trend: return "trend template under 6"
    if not dybde_bra: return "basen for dyp"
    if not ikke_for_hoy: return "mer enn 3 % over pivot"
    return "ikke signal"


def status_kode(bar_index, close, setup, b_bar, b_piv, svak_bar, svak_piv):
    svak_sist = svak_bar > b_bar
    bb = svak_bar if svak_sist else b_bar
    bp = svak_piv if svak_sist else b_piv
    d = bar_index - bb if bb >= 0 else 1000000
    if setup:
        return 1
    if d <= STATUS_D:
        if close < bp:
            return 5
        if d <= FERSK_D and close <= bp * (1 + OVER_PCT / 100):
            return 3 if svak_sist else 2
        return 4
    return 0


def kjor(o, h, l, c, v) -> dict:
    """Kjør Pine-logikken på lister med OHLCV. Returnerer handler, brudd uten volum,
    status per bar og tilstanden på siste bar."""
    n = len(c)
    O, H, L, C, V = Serie(), Serie(), Serie(), Serie(), Serie()
    vol_nz, oms_s = [], []
    sma50_s, sma200_s = Serie(), Serie()
    mot_s = Serie()
    vcp_ok_s, vcp_klar_s, vcp_pivot_s, vcp_stop_s = Serie(), Serie(), Serie(), Serie()

    pos40 = False; pos40_inn = na; pos40_stop = na; pos40_bar = -1
    pos_v = False; pos_v_inn = na; pos_v_stop = na; pos_v_bar = -1
    b40_bar, b40_piv, b40_stop = -1, na, na
    b40_svak_bar, b40_svak_piv, b40_svak_stop, b40_svak_grunn = -1, na, na, ""
    b_vcp_bar, b_vcp_piv, b_vcp_stop = -1, na, na
    b_svak_bar, b_svak_piv, b_svak_stop, v_svak_grunn = -1, na, na, ""
    p_typ, p_idx, p_pri = [], [], []

    lv = {t: dict(aktiv=False, bar=-1, piv=na, stop=na, snitt=na, vr0=na, beste=na, vol_dag=-1)
          for t in ("40D", "VCP")}
    handler, lavvol, per_bar = [], [], []
    vcp_naa = None

    for bar_index in range(n):
        O.append(o[bar_index]); H.append(h[bar_index]); L.append(l[bar_index])
        C.append(c[bar_index]); V.append(v[bar_index])
        close, high, low, open_, volume = C[-1], H[-1], L[-1], O[-1], V[-1]
        vol_nz.append(nz(volume))
        oms_s.append(close * nz(volume))

        # ───── Volum og trend ─────
        vol_snitt = sma(vol_nz[:-1], 50)          # ta.sma(nz(volume), 50)[1]
        rvol = volume / vol_snitt if (not isna(vol_snitt) and vol_snitt > 0) else na
        vol_ok = not isna(rvol) and rvol >= VOLFAK
        oms20 = sma(oms_s, 20)
        likvid = MIN_OMS == 0 or (not isna(oms20) and oms20 >= MIN_OMS)

        sma50 = sma(C, 50); sma150 = sma(C, 150); sma200 = sma(C, 200)
        sma50_s.append(sma50); sma200_s.append(sma200)
        hoy52 = highest(H, 252); lav52 = lowest(L, 252)
        gt = lambda a, b: not isna(a) and not isna(b) and a > b
        ge = lambda a, b: not isna(a) and not isna(b) and a >= b
        tt = ((1 if gt(close, sma150) and gt(close, sma200) else 0) + (1 if gt(sma150, sma200) else 0)
              + (1 if gt(sma200, sma200_s.bak(22)) else 0)
              + (1 if gt(sma50, sma150) and gt(sma150, sma200) else 0) + (1 if gt(close, sma50) else 0)
              + (1 if ge(close, lav52 * 1.30 if not isna(lav52) else na) else 0)
              + (1 if ge(close, hoy52 * 0.75 if not isna(hoy52) else na) else 0))
        tt_ok = MIN_TT == 0 or tt >= MIN_TT

        # ───── 40D-base-brudd ─────
        mot = highest(H[:-1], LEN40)
        base_lav = lowest(L[:-1], LEN40)
        mot_s.append(mot)
        dybde40 = (mot - base_lav) / mot if not isna(mot) else na
        filt40 = (not isna(dybde40) and dybde40 <= DYBDE40_PCT / 100) and tt_ok
        kryss40 = gt(close, mot) and (not isna(C.bak(1)) and not isna(mot_s.bak(1)) and C.bak(1) <= mot_s.bak(1))
        under_tak40 = not isna(mot) and close <= mot * (1 + OVER_PCT / 100)
        brudd40 = (kryss40 and likvid and not pos40 and filt40 and not isna(rvol) and rvol >= VOLFAK40
                   and under_tak40)
        stop40 = pmax(base_lav, close * (1 - MAKS_STOP / 100))
        svak40 = kryss40 and not brudd40 and not pos40
        if brudd40:
            b40_bar, b40_piv, b40_stop = bar_index, mot, stop40
        if svak40:
            b40_svak_bar, b40_svak_piv, b40_svak_stop = bar_index, mot, stop40
            b40_svak_grunn = svak_grunn(not isna(rvol) and rvol >= VOLFAK40, likvid, tt_ok,
                                        not isna(dybde40) and dybde40 <= DYBDE40_PCT / 100, under_tak40)

        # ───── VCP-brudd mot gårsdagens mønster ─────
        # vcpOk[1], vcpKlar[1], vcpPivot[1], vcpStop[1] (dagens verdier er ikke lagt til ennå)
        ok1 = vcp_ok_s.bak(0) if vcp_ok_s else False
        klar1 = vcp_klar_s.bak(0) if vcp_klar_s else False
        piv1, stop1 = vcp_pivot_s.bak(0), vcp_stop_s.bak(0)
        vcp_kryss = (ok1 and klar1 and ge(close, piv1)
                     and not isna(C.bak(1)) and not isna(piv1) and C.bak(1) < piv1)
        under_tak_v = not isna(piv1) and close <= piv1 * (1 + OVER_PCT / 100)
        vcp_brudd = vcp_kryss and vol_ok and tt_ok and likvid and not pos_v and under_tak_v
        vcp_svak = vcp_kryss and not vcp_brudd and not pos_v
        if vcp_brudd:
            b_vcp_bar, b_vcp_piv = bar_index, piv1
            b_vcp_stop = pmax(stop1, close * (1 - MAKS_STOP / 100))
        gaarsdagens_moenster = vcp_naa  # arrays holder fortsatt gårsdagens mønster

        # ───── VCP: ny beregning ─────
        vcp_ok = False; vcp_klar = False; vcp_pivot = na; vcp_pivot_i = -1; vcp_stop = na
        vcp_avst = na; vcp_ant = 0; vcp_siste = na
        h_max = highest(H, 2 * SVING_V + 1)
        l_min = lowest(L, 2 * SVING_V + 1)
        if bar_index >= 2 * SVING_V and H.bak(SVING_V) == h_max:
            p_typ.append(1); p_idx.append(bar_index - SVING_V); p_pri.append(H.bak(SVING_V))
        if bar_index >= 2 * SVING_V and L.bak(SVING_V) == l_min:
            p_typ.append(-1); p_idx.append(bar_index - SVING_V); p_pri.append(L.bak(SVING_V))
        vindu_start = bar_index - VCP_LOOK + 1
        while p_idx and p_idx[0] < vindu_start + SVING_V:
            p_typ.pop(0); p_idx.pop(0); p_pri.pop(0)

        s_typ, s_idx, s_pri = [], [], []
        for t, i_, p in zip(p_typ, p_idx, p_pri):
            if s_typ and s_typ[-1] == t:
                if (t == 1 and p > s_pri[-1]) or (t == -1 and p < s_pri[-1]):
                    s_idx[-1] = i_; s_pri[-1] = p
            else:
                s_typ.append(t); s_idx.append(i_); s_pri.append(p)

        k_top_i, k_top, k_bot_i, k_bot, k_dyp = [], [], [], [], []
        for k in range(len(s_typ) - 1):
            if s_typ[k] == 1 and s_typ[k + 1] == -1:
                tp, bn = s_pri[k], s_pri[k + 1]
                d = (tp - bn) / tp if tp > 0 else 0.0
                if d >= STOY_PCT / 100:
                    k_top_i.append(s_idx[k]); k_top.append(tp)
                    k_bot_i.append(s_idx[k + 1]); k_bot.append(bn); k_dyp.append(d)
        v_nc = len(k_dyp)
        vcp_naa = None
        if v_nc >= MIN_K:
            s0 = v_nc - 1
            for i_ in range(v_nc - 2, -1, -1):
                if k_dyp[i_] >= k_dyp[s0] / TOL_F:
                    s0 = i_
                else:
                    break
            if v_nc - s0 > MAKS_K:
                s0 = v_nc - MAKS_K
            ant = v_nc - s0
            if ant >= MIN_K and k_dyp[v_nc - 1] <= SISTE_MAKS / 100:
                vcp_ok = True
                vcp_ant = ant
                vcp_pivot = k_top[v_nc - 1]
                vcp_pivot_i = k_top_i[v_nc - 1]
                vcp_siste = k_dyp[v_nc - 1]
                vcp_avst = (vcp_pivot - close) / vcp_pivot
                vcp_klar = vcp_avst <= UNDER_MAKS / 100
                fra_i = vcp_pivot_i                       # stopMet = "Siste kontraksjons bunn"
                vcp_stop = min(L.bak(k) for k in range(bar_index - fra_i + 1))
                punkter = []
                for j in range(s0, v_nc):
                    punkter += [(k_top_i[j], k_top[j]), (k_bot_i[j], k_bot[j])]
                vcp_naa = {"punkter": punkter, "dybder": k_dyp[s0:v_nc]}
        vcp_ok_s.append(vcp_ok); vcp_klar_s.append(vcp_klar)
        vcp_pivot_s.append(vcp_pivot); vcp_stop_s.append(vcp_stop)

        # ───── Setups nå ─────
        vcp_setup = vcp_ok and vcp_klar and close < vcp_pivot and tt_ok and likvid
        vcp_stop_naa = pmax(vcp_stop, vcp_pivot * (1 - MAKS_STOP / 100)) if vcp_ok else na
        base_lav_naa = lowest(L, LEN40)
        stop40_naa = pmax(base_lav_naa, mot * (1 - MAKS_STOP / 100) if not isna(mot) else na)
        setup40 = (not isna(mot) and close <= mot and close >= mot * (1 - NAER40_PCT / 100)
                   and not isna(base_lav_naa) and (mot - base_lav_naa) / mot <= DYBDE40_PCT / 100
                   and tt_ok and likvid and not pos40)

        # ───── Brudd uten nok volum ─────
        lv40_ny = (kryss40 and not brudd40 and not pos40 and likvid and filt40 and under_tak40
                   and not isna(rvol) and rvol < VOLFAK40)
        lv_v_ny = (vcp_kryss and not vcp_brudd and not pos_v and likvid and tt_ok and under_tak_v
                   and not isna(rvol) and rvol < VOLFAK)
        for typ, krav in (("40D", VOLFAK40), ("VCP", VOLFAK)):
            s = lv[typ]
            if s["aktiv"] and bar_index > s["bar"]:
                d = bar_index - s["bar"]
                if d > LV_DAGER or close < s["piv"]:
                    s["aktiv"] = False
                else:
                    vr = volume / s["snitt"] if s["snitt"] > 0 else na
                    s["beste"] = max(nz(s["beste"]), nz(vr))
                    if s["vol_dag"] < 0 and not isna(vr) and vr >= krav and close <= s["piv"] * (1 + OVER_PCT / 100):
                        s["vol_dag"] = d
                        s["rad"]["vol_i"] = bar_index
                        s["rad"]["vol_vr"] = vr
        for typ, ny, piv, stp, krav in (("40D", lv40_ny, mot, stop40, VOLFAK40),
                                        ("VCP", lv_v_ny, piv1, pmax(stop1, close * (1 - MAKS_STOP / 100)), VOLFAK)):
            if ny:
                rad = {"type": typ, "i": bar_index, "pivot": piv, "stopp": stp, "vr0": rvol, "krav": krav,
                       "vol_i": None, "vol_vr": None}
                lv[typ] = dict(aktiv=True, bar=bar_index, piv=piv, stop=stp, snitt=vol_snitt, vr0=rvol,
                               beste=na, vol_dag=-1, rad=rad)
                lavvol.append(rad)
        if brudd40:
            lv["40D"]["aktiv"] = False
        if vcp_brudd:
            lv["VCP"]["aktiv"] = False

        # ───── Handler: exit, så kjøp ─────
        if pos40 and bar_index > pos40_bar:
            hit = low <= pos40_stop
            if hit or gt(sma50, close):
                ut = min(open_, pos40_stop) if hit else close
                handler[pos40_h].update(ut_i=bar_index, ut=ut, grunn="stopp" if hit else "close < SMA50")
                pos40 = False
        if pos_v and bar_index > pos_v_bar:
            hit = low <= pos_v_stop
            if hit or gt(sma50, close):
                ut = min(open_, pos_v_stop) if hit else close
                handler[pos_v_h].update(ut_i=bar_index, ut=ut, grunn="stopp" if hit else "close < SMA50")
                pos_v = False
        if brudd40:
            pos40, pos40_inn, pos40_stop, pos40_bar = True, close, stop40, bar_index
            handler.append({"type": "40D", "inn_i": bar_index, "inn": close, "stopp": stop40, "pivot": mot,
                            "tt": tt, "ut_i": None})
            pos40_h = len(handler) - 1
        if vcp_brudd:
            pos_v, pos_v_inn, pos_v_stop, pos_v_bar = True, close, b_vcp_stop, bar_index
            handler.append({"type": "VCP", "inn_i": bar_index, "inn": close, "stopp": b_vcp_stop, "pivot": piv1,
                            "tt": tt, "ut_i": None,
                            "punkter": gaarsdagens_moenster["punkter"] if gaarsdagens_moenster else []})
            pos_v_h = len(handler) - 1

        # ───── Status ─────
        if vcp_svak:
            b_svak_bar, b_svak_piv = bar_index, piv1
            b_svak_stop = pmax(stop1, close * (1 - MAKS_STOP / 100))
            v_svak_grunn = svak_grunn(vol_ok, likvid, tt_ok, True, under_tak_v)
        vcp_status = status_kode(bar_index, close, vcp_setup, b_vcp_bar, b_vcp_piv, b_svak_bar, b_svak_piv)
        s40_status = status_kode(bar_index, close, setup40, b40_bar, b40_piv, b40_svak_bar, b40_svak_piv)

        per_bar.append({
            "tt": tt, "likvid": likvid, "rvol": rvol, "mot": mot,
            "vcp_ok": vcp_ok, "vcp_pivot": vcp_pivot, "vcp_stop_naa": vcp_stop_naa, "vcp_ant": vcp_ant,
            "vcp_siste": vcp_siste, "vcp_avst": vcp_avst, "vcp_setup": vcp_setup, "setup40": setup40,
            "vcp_status": vcp_status, "d40_status": s40_status,
            "lv": [(t, x["bar"], x["vol_dag"]) for t, x in lv.items() if x["aktiv"]],
        })

    # Tilstand på siste bar, i samme form som motor.k2.kjor()["naa"]
    siste = per_bar[-1]
    naa = {"tt": siste["tt"], "likvid": siste["likvid"],
           "vcp_status": siste["vcp_status"], "d40_status": siste["d40_status"]}
    naa["vcp"] = None if not siste["vcp_ok"] else {
        "pivot": siste["vcp_pivot"], "stopp": siste["vcp_stop_naa"], "avstand": siste["vcp_avst"],
        "antall": siste["vcp_ant"], "siste": siste["vcp_siste"], "pivot_i": vcp_pivot_i,
        "punkter": vcp_naa["punkter"], "dybder": vcp_naa["dybder"],
        "setup": bool(siste["vcp_setup"] and not pos_v)}
    naa["d40"] = None if isna(siste["mot"]) else {
        "pivot": siste["mot"], "stopp": stop40_naa, "avstand": (siste["mot"] - c[-1]) / siste["mot"],
        "dybde": (siste["mot"] - base_lav_naa) / siste["mot"], "setup": siste["setup40"]}
    for key, bb, bp, bs, sb, sp, ss, sg in (
            ("vcp", b_vcp_bar, b_vcp_piv, b_vcp_stop, b_svak_bar, b_svak_piv, b_svak_stop, v_svak_grunn),
            ("d40", b40_bar, b40_piv, b40_stop, b40_svak_bar, b40_svak_piv, b40_svak_stop, b40_svak_grunn)):
        svak_sist = sb > bb
        i_ = sb if svak_sist else bb
        naa[key + "_brudd"] = None if i_ < 0 else {
            "i": i_, "pivot": sp if svak_sist else bp, "stopp": ss if svak_sist else bs,
            "signal": not svak_sist, "grunn": sg if svak_sist else ""}
    naa["lv"] = [{"type": t, "i": s["bar"], "pivot": s["piv"], "stopp": s["stop"], "vr0": s["vr0"],
                  "beste": None if isna(s["beste"]) else s["beste"], "voldag": s["vol_dag"],
                  "dag": n - 1 - s["bar"]}
                 for t, s in lv.items() if s["aktiv"]]
    naa["aapne"] = [p for p in handler if p["ut_i"] is None]
    return {"handler": handler, "lavvol": lavvol, "per_bar": per_bar, "naa": naa}
