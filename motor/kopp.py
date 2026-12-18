"""kopp.py – kopp og hank (cup with handle, O'Neil), funnet med faste regler på dagsdata.

Mønsteret, fra venstre:
  1. Opptrend på minst 30 % fram til venstre kant (en tydelig topp).
  2. Koppen: kursen faller 12–35 % og bruker 7–65 uker på å komme tilbake. Bunnen skal være rund,
     ikke en V: bunnen ligger ikke helt i starten eller slutten, og kursen er en stund nede i bunnen.
  3. Høyre kant: kursen er tilbake til maks 10 % under venstre kant.
  4. Hanken: 1–5 uker der kursen driver litt ned eller sidelengs fra høyre kant, maks 12 % ned
     og i øvre halvdel av koppen. Helst med lavt volum.
  5. Pivot = toppen av høyre kant. Brudd = close over pivot.
Kjøpssignal (for backtest og visning): brudd med volum minst 1,4 × snitt 50 d, close maks 3 % over
pivot og omsetning minst 0,5 mill kr. Stopp = laveste i hanken, men maks 7 % under kjøp.
Salg som i K2: Low treffer stoppen, ellers close under SMA50.

Alt regnes «as-of»: status på en dag bruker bare kurser fram til og med den dagen.
Bare til informasjon i appen; ikke en del av regelsett K2.
"""
from __future__ import annotations
import math
import numpy as np

SV = 10              # venstre kant: høyeste High fra 40 dager før til 10 dager etter
FOR_OPP = 0.30       # opptrend før koppen: minst 30 % fra laveste siste 130 dager
DYP_MIN, DYP_MAKS = 0.12, 0.35
KOPP_MIN, KOPP_MAKS = 35, 325          # 7–65 uker
HOYRE_MIN = 0.90     # høyre kant minst 90 % av venstre
OVER_VENSTRE = 1.05  # går kursen mer enn 5 % over venstre kant uten hank, er det ikke lenger en kopp
HANK_MIN, HANK_MAKS = 5, 25
HANK_DYP = 0.12
BUNN_POS = (0.15, 0.85)  # bunnens plass i koppen (andel av lengden)
BUNN_DAGER = 0.10    # minst 10 % av dagene i nederste tredjedel: rund bunn, ikke V
VOLFAK = 1.4
OVER = 0.03
MIN_OMS = 500_000
MAKS_STOP = 0.07
FERSK_D = 5

STATUS = {0: "Ingen", 1: "Høyre side", 2: "Hank dannes", 3: "Klar ved pivot", 4: "Ferskt brudd"}


def _rund(l, p, b, r, bunn, topp):
    """Er koppen rund nok? Bunnens plass og tid i nederste tredjedel."""
    lengde = r - p
    if lengde <= 0: return False
    pos = (b - p) / lengde
    if not (BUNN_POS[0] <= pos <= BUNN_POS[1]): return False
    grense = bunn + (topp - bunn) / 3
    nede = int(np.sum(l[p:r + 1] <= grense))
    return nede >= max(3, BUNN_DAGER * lengde)


def finn(o, h, l, c, v, vsn, oms, sma50, tt=None) -> dict:
    """Alle kopper som nådde hanken (eller er i gang nå), med brudd og handler.
    Returnerer {"monstre": [...], "handler": [...], "naa": {...} eller None}."""
    o, h, l, c, v = (np.asarray(x, float) for x in (o, h, l, c, v))
    vsn = np.asarray(vsn, float); oms = np.asarray(oms, float); sma50 = np.asarray(sma50, float)
    n = len(c); monstre = []; naa = None; i_fra = 0
    for p in range(40, n):
        if p < i_fra: continue
        hp = h[p]
        if hp < np.max(h[p - 40:min(n, p + SV + 1)]): continue           # ikke en tydelig topp
        if hp < (1 + FOR_OPP) * np.min(l[max(0, p - 130):p]): continue  # ingen opptrend før
        m = _gaa(p, o, h, l, c, v, vsn, oms, sma50, tt, n)
        if m is None: continue
        monstre.append(m)
        i_fra = m["slutt"] + 1                                           # neste kopp starter etter denne
    # Nåstatus: et mønster som fortsatt pågår på siste dag, eller et ferskt brudd.
    for m in reversed(monstre):
        if m["utfall"] == "aktiv" or (m["utfall"] == "brudd" and n - 1 - m["brudd"] <= FERSK_D and m.get("signal")):
            naa = m; break
    handler = [m["handel"] for m in monstre if m.get("handel")]
    return {"monstre": monstre, "handler": handler, "naa": naa}


def _gaa(p, o, h, l, c, v, vsn, oms, sma50, tt, n):
    """Følger koppen fra venstre kant p. None hvis det aldri ble en kopp med høyre side."""
    hp = h[p]; b = p; bunn = math.inf; r = -1; hank_lav = math.inf; hoyre = False
    for j in range(p + 1, n):
        if r < 0:                                                       # koppen
            if l[j] < bunn: bunn, b = l[j], j
            dyp = 1 - bunn / hp
            if dyp > DYP_MAKS: return None
            if h[j] > hp and (j - p < KOPP_MIN or dyp < DYP_MIN): return None   # ny topp for tidlig: ingen kopp
            if j - p > KOPP_MAKS: return None
            if dyp >= DYP_MIN and j - b >= 5 and c[j] >= bunn + (hp - bunn) / 2: hoyre = True
            if hoyre and h[j] >= hp * HOYRE_MIN and j - p >= KOPP_MIN:
                r = j; hank_lav = math.inf
            continue
        k = j - r                                                       # høyre kant funnet: hank eller brudd
        if h[j] > h[r]:
            if k >= HANK_MIN and c[j] > h[r]:                           # brudd fra hanken
                if not _rund(l, p, b, r, bunn, hp): return None
                return _brudd(p, b, r, j, hp, bunn, hank_lav, o, h, l, c, v, vsn, oms, sma50, tt, n)
            if h[j] > hp * OVER_VENSTRE: return None                    # løp videre uten hank
            r = j; hank_lav = math.inf; continue                        # høyre kant fortsetter opp
        hank_lav = min(hank_lav, l[j])
        midt = bunn + (h[r] - bunn) / 2
        feil = "hanken for dyp" if hank_lav < midt or 1 - hank_lav / h[r] > HANK_DYP else "hanken for lang" if k > HANK_MAKS else ""
        if feil:
            if k > HANK_MIN and _rund(l, p, b, r, bunn, hp):
                return _m(p, b, r, j, hp, bunn, hank_lav, "feilet", grunn=feil)
            return None
    # Mønsteret pågår fortsatt på siste dag.
    j = n - 1
    if j < p + SV: return None                                          # venstre kant ikke bekreftet ennå
    if r >= 0:
        if not _rund(l, p, b, r, bunn, hp): return None
        k = j - r
        if k == 0:                                                      # står på ny topp av høyre side: ingen hank ennå
            return _m(p, b, r, j, hp, bunn, None, "aktiv", status=1, pivot=h[r])
        return _m(p, b, r, j, hp, bunn, hank_lav, "aktiv", status=3 if k >= HANK_MIN else 2, pivot=h[r], hank_d=k)
    if hoyre:
        return _m(p, b, None, j, hp, bunn, None, "aktiv", status=1, pivot=hp)
    return None


def _m(p, b, r, slutt, topp, bunn, hank_lav, utfall, **x):
    d = {"p": p, "b": b, "r": r, "slutt": slutt, "topp": topp, "bunn": bunn, "dyp": 1 - bunn / topp,
         "hank_lav": None if hank_lav is None or hank_lav == math.inf else hank_lav, "utfall": utfall}
    d.update(x); return d


def _brudd(p, b, r, j, hp, bunn, hank_lav, o, h, l, c, v, vsn, oms, sma50, tt, n):
    piv = h[r]; rvol = v[j] / vsn[j] if vsn[j] > 0 else math.nan
    stopp = max(hank_lav, c[j] * (1 - MAKS_STOP))
    grunner = []
    if not (rvol >= VOLFAK): grunner.append("mangler volum")
    if c[j] > piv * (1 + OVER): grunner.append("mer enn 3 % over pivot")
    if not (oms[j] >= MIN_OMS): grunner.append("lav likviditet")
    m = _m(p, b, r, j, hp, bunn, hank_lav, "brudd", brudd=j, pivot=piv, rvol=rvol, stopp=stopp,
           signal=not grunner, grunn=", ".join(grunner), tt=None if tt is None else int(tt[j]))
    if not grunner:
        inn = c[j]
        for k in range(j + 1, n):                                       # salg som i K2
            if l[k] <= stopp:
                ut = min(o[k], stopp); grunn = "stopp"; break
            if c[k] < sma50[k]:
                ut = c[k]; grunn = "close under SMA50"; break
        else:
            k = None; ut = None; grunn = None
        pct = None if ut is None else ut / inn - 1
        m["handel"] = {"inn_i": j, "inn": inn, "stopp": stopp, "pivot": piv, "rvol": rvol, "tt": m["tt"],
                       "ut_i": k, "ut": ut, "grunn": grunn, "pct": pct,
                       "R": None if pct is None else pct / ((inn - stopp) / inn)}
    return m
