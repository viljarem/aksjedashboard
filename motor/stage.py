"""stage.py – Weinsteins fire stadier, bestemt av 30-ukers snittet (SMA150) og kursen.

  Stage 1  bunn:      etter en nedtrend flater snittet ut, og kursen går sidelengs rundt det
  Stage 2  opptrend:  kurs over snittet, og snittet stiger
  Stage 3  topp:      etter en opptrend flater snittet ut, og kursen går sidelengs rundt det
  Stage 4  nedtrend:  kurs under snittet, og snittet faller

Et nytt stadium må holde i BEKREFT dager før det teller, så indikatoren ikke hopper fram og tilbake
hver gang kursen krysser snittet. Når det teller, regnes det fra første dag i rekken.
Bare til informasjon i appen; ikke en del av regelsett K2.
"""
from __future__ import annotations
import numpy as np

SNITT = 150        # 30 uker
HELNING_D = 20     # helningen måles over 20 handelsdager (ca. 4 uker)
TERSKEL = 0.01     # snittet stiger/faller når det har endret seg minst 1 % på 20 dager
BEKREFT = 10       # dager et nytt stadium må holde


def stadier(c: np.ndarray) -> np.ndarray:
    """Stadium 1–4 per dag (0 = for kort historikk). c: sluttkurser."""
    c = np.asarray(c, float); n = len(c)
    ut = np.zeros(n, dtype=np.int8)
    if n < SNITT + HELNING_D:
        return ut
    s = np.convolve(c, np.ones(SNITT) / SNITT, mode="valid")          # s[k] = snitt for dag k + SNITT - 1
    sma = np.full(n, np.nan); sma[SNITT - 1:] = s
    tilstand = 0; start = 0; kand = 0; kand_start = 0; rekke = 0
    for i in range(SNITT - 1 + HELNING_D, n):
        hel = sma[i] / sma[i - HELNING_D] - 1
        if c[i] > sma[i] and hel > TERSKEL: raa = 2
        elif c[i] < sma[i] and hel < -TERSKEL: raa = 4
        else: raa = 0                                                  # nøytral: ingen tydelig trend
        if tilstand == 0:
            tilstand = raa or (1 if hel <= 0 else 3); start = i
            ut[i] = tilstand; continue
        onsket = raa or (3 if tilstand == 2 else 1 if tilstand == 4 else tilstand)
        if onsket == tilstand:
            rekke = 0
        else:
            if onsket != kand or rekke == 0:
                kand, kand_start, rekke = onsket, i, 0
            rekke += 1
            if rekke >= BEKREFT:
                tilstand, start, rekke = kand, kand_start, 0
                ut[kand_start:i + 1] = tilstand
                continue
        ut[i] = tilstand
    return ut


def segmenter(st: np.ndarray) -> list[tuple[int, int]]:
    """[(første indeks, stadium), ...] for hvert sammenhengende stadium (uten 0)."""
    seg = []
    for i, x in enumerate(st):
        x = int(x)
        if x and (not seg or seg[-1][1] != x):
            seg.append((i, x))
    return seg
