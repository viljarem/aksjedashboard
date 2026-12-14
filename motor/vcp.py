"""VCP regnet for hver dag (as-of), samme logikk som finn_vcp i Pine/kurs-data."""
from __future__ import annotations
import numpy as np
from numba import njit
from . import parametre as P


@njit(cache=True)
def _sving(hoy, lav, w):
    n = len(hoy)
    topp = np.zeros(n, np.bool_)
    bunn = np.zeros(n, np.bool_)
    for i in range(w, n - w):
        if hoy[i] == hoy[i - w:i + w + 1].max():
            topp[i] = True
        if lav[i] == lav[i - w:i + w + 1].min():
            bunn[i] = True
    return topp, bunn


@njit(cache=True)
def _serie(hoy, lav, topp, bunn, t, lookback, w, stoy, tol, maks_k, typ, idx, kt, kb, kd):
    """Kontraksjonsserien slik den ser ut ved close dag t. Returnerer (k, start)."""
    s = max(0, t - lookback + 1)
    m = 0
    for i in range(s + w, t - w + 1):
        for ty in (1, 0):
            er = topp[i] if ty == 1 else bunn[i]
            if not er:
                continue
            if m > 0 and typ[m - 1] == ty:
                f = idx[m - 1]
                if ty == 1 and hoy[i] > hoy[f]:
                    idx[m - 1] = i
                elif ty == 0 and lav[i] < lav[f]:
                    idx[m - 1] = i
            else:
                typ[m] = ty
                idx[m] = i
                m += 1
    k = 0
    for j in range(m - 1):
        if typ[j] == 1 and typ[j + 1] == 0:
            tp = hoy[idx[j]]
            if tp <= 0:
                continue
            dyp = (tp - lav[idx[j + 1]]) / tp
            if dyp >= stoy:
                kt[k] = idx[j]
                kb[k] = idx[j + 1]
                kd[k] = dyp
                k += 1
    if k < 2:
        return k, -1
    start = k - 1
    for j in range(k - 2, -1, -1):
        if kd[j] >= kd[start] / tol:
            start = j
        else:
            break
    if k - start > maks_k:
        start = k - maks_k
    return k, start


@njit(cache=True)
def _per_dag(hoy, lav, lookback, w, stoy, tol, min_k, maks_k, siste_maks):
    n = len(hoy)
    topp, bunn = _sving(hoy, lav, w)
    ok = np.zeros(n, np.bool_)
    ant = np.zeros(n, np.int64)
    siste = np.full(n, np.nan)
    pivot = np.full(n, np.nan)
    pivot_i = np.full(n, -1, np.int64)
    stop = np.full(n, np.nan)
    typ = np.empty(lookback * 2 + 4, np.int64)
    idx = np.empty(lookback * 2 + 4, np.int64)
    kt = np.empty(lookback + 2, np.int64)
    kb = np.empty(lookback + 2, np.int64)
    kd = np.empty(lookback + 2, np.float64)
    for t in range(2 * w, n):
        k, start = _serie(hoy, lav, topp, bunn, t, lookback, w, stoy, tol, maks_k, typ, idx, kt, kb, kd)
        if start < 0:
            continue
        a = k - start
        if a >= min_k and kd[k - 1] <= siste_maks:
            ok[t] = True
            ant[t] = a
            siste[t] = kd[k - 1]
            pivot[t] = hoy[kt[k - 1]]
            pivot_i[t] = kt[k - 1]
            stop[t] = lav[kt[k - 1]:t + 1].min()   # siste kontraksjons bunn (Pine: stopMet)
    return ok, ant, siste, pivot, pivot_i, stop


def per_dag(hoy: np.ndarray, lav: np.ndarray):
    return _per_dag(hoy, lav, P.VCP_LOOK, P.SVING, P.STOY, P.TOL, P.MIN_K, P.MAKS_K, P.SISTE_MAKS)


def moenster(hoy: np.ndarray, lav: np.ndarray, t: int) -> dict | None:
    """Sikksakk-punktene og dybdene i VCP-serien ved close dag t (til chartet)."""
    L = P.VCP_LOOK
    topp, bunn = _sving(hoy, lav, P.SVING)
    typ = np.empty(L * 2 + 4, np.int64); idx = np.empty(L * 2 + 4, np.int64)
    kt = np.empty(L + 2, np.int64); kb = np.empty(L + 2, np.int64); kd = np.empty(L + 2, np.float64)
    k, start = _serie(hoy, lav, topp, bunn, t, L, P.SVING, P.STOY, P.TOL, P.MAKS_K, typ, idx, kt, kb, kd)
    if start < 0:
        return None
    pkt = []
    for j in range(start, k):
        pkt.append((int(kt[j]), float(hoy[kt[j]])))
        pkt.append((int(kb[j]), float(lav[kb[j]])))
    return {"punkter": pkt, "dybder": [float(x) for x in kd[start:k]]}
