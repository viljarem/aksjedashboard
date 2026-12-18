"""marked.py – markedshelse etter Stockbee-metoden (Market Monitor), tilpasset Oslo Børs.

Samme utregning som brukerens Sheets-skript: bare likvide aksjer teller (snittomsetning siste 20 dager
minst 0,5 mill kr), og hver dag telles aksjer som har steget eller falt mye.
  u4/d4     opp/ned minst 4 % i dag
  uq/dq     opp/ned minst 25 % siste kvartal (63 handelsdager)
  um/dm     opp/ned minst 25 % siste måned (21 handelsdager)
  u34/d34   opp/ned minst 13 % siste 34 handelsdager
  r5/r10    sum opp 4 % delt på sum ned 4 % siste 5 og 10 dager
  t2108     andel over 40-dagers snitt
  o50       andel over 50-dagers snitt
Regime (som kolonne P i arket):
  BULL (G)  uq > dq og u34 > d34 og r5 ≥ 0,8
  BEAR (R)  dq ≥ uq og d34 ≥ u34 og r5 < 1,5
  HOLD (Y)  ellers
Like mange opp som ned teller som BEAR, som i arket (≥).
Avvik fra arket: ingen aksjer ned 4 % siste dager gir ratio «uendelig» (positivt) og ingen bevegelse i det hele tatt
gir 1 (nøytralt), der arket gir 0. Det slo ikke inn på de virkelige dataene siden 2017.

Testet mot K2-handlene siden 2017: ingen sikker forskjell mellom regimene. Bare til informasjon.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

MIN_OMS = 500_000
START = 63          # trenger et kvartal med historikk


def beregn(C: pd.DataFrame, V: pd.DataFrame) -> pd.DataFrame:
    """C og V: sluttkurs og volum, rader = handelsdager (stigende), kolonner = aksjer, NaN der aksjen ikke handlet."""
    oms20 = (C * V).rolling(20, min_periods=1).mean()
    L = (oms20 >= MIN_OMS) & C.notna()

    def telling(k, grense):
        e = C / C.shift(k) - 1
        return ((e >= grense) & L).sum(axis=1), ((e <= -grense) & L).sum(axis=1)

    u4, d4 = telling(1, 0.04)
    uq, dq = telling(63, 0.25)
    um, dm = telling(21, 0.25)
    u34, d34 = telling(34, 0.13)
    def ratio(k):
        u, d = u4.rolling(k).sum(), d4.rolling(k).sum()
        with np.errstate(divide="ignore", invalid="ignore"):
            r = u / d
        return r.where(d > 0, np.where(u > 0, np.inf, 1.0))   # ingen fall: positivt; ingen bevegelse: nøytralt
    r5, r10 = ratio(5), ratio(10)
    n = L.sum(axis=1)
    s40 = C.rolling(40, min_periods=20).mean()
    s50 = C.rolling(50, min_periods=50).mean()
    t2108 = ((C > s40) & L & s40.notna()).sum(axis=1) / (L & s40.notna()).sum(axis=1).replace(0, np.nan)
    o50 = ((C > s50) & L & s50.notna()).sum(axis=1) / (L & s50.notna()).sum(axis=1).replace(0, np.nan)
    bull = (uq > dq) & (u34 > d34) & (r5 >= 0.8)
    bear = (dq >= uq) & (d34 >= u34) & (r5 < 1.5)
    regime = pd.Series(np.where(n == 0, "Y", np.where(bull, "G", np.where(bear, "R", "Y"))), index=C.index)   # uten likvide aksjer: ingen data
    ut = pd.DataFrame({"n": n, "u4": u4, "d4": d4, "uq": uq, "dq": dq, "um": um, "dm": dm, "u34": u34, "d34": d34,
                       "r5": r5, "r10": r10, "t2108": t2108, "o50": o50, "regime": regime})
    return ut.iloc[START:]


def til_json(m: pd.DataFrame, dag) -> dict:
    """Kompakt format til appen: én liste per felt, prosent som heltall i tideler, ratio med to desimaler."""
    def ratio(s): return [None if not np.isfinite(x) else round(float(x), 2) for x in s]
    def pst(s): return [None if pd.isna(x) else int(round(float(x) * 1000)) for x in s]
    ut = {"d": [dag(x) for x in m.index], "regime": "".join(m["regime"]), "r5": ratio(m["r5"]), "r10": ratio(m["r10"]),
          "t2108": pst(m["t2108"]), "o50": pst(m["o50"])}
    for k in ("n", "u4", "d4", "uq", "dq", "um", "dm", "u34", "d34"):
        ut[k] = [int(x) for x in m[k]]
    return ut
