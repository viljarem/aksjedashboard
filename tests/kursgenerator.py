"""Syntetiske dagskurser som gir mange 40D- og VCP-situasjoner (brudd, brudd uten volum,
setups, stopp og exit under SMA50), så motoren og Pine-fasiten kan sammenlignes."""
from __future__ import annotations
import numpy as np
import pandas as pd


def _segment(rng, fra: float, til: float, dager: int, stoy: float) -> list[float]:
    """Close fra `fra` mot `til` over `dager` dager, med støy rundt linjen."""
    linje = np.linspace(fra, til, dager + 1)[1:]
    return list(linje * np.exp(rng.normal(0, stoy, dager)))


def lag_kurser(seed: int, n: int = 900, nedtrend_forst: bool = True, start: str = "2020-01-01") -> pd.DataFrame:
    """OHLCV med dato som indeks.

    nedtrend_forst=True starter med ca. 270 dager nedtrend, så trend template er under 6
    hele oppvarmingsperioden (de første 252 dagene, der Pine og pandas regner 52-ukers
    høy/lav ulikt). Da kan ingen signaler avhenge av oppvarmingen.
    """
    rng = np.random.default_rng(seed)
    stoy = rng.uniform(0.004, 0.012)
    pris = 100.0
    c: list[float] = []
    if nedtrend_forst:
        c += _segment(rng, pris, pris * 0.55, 270, stoy)
        pris = c[-1]
    while len(c) < n:
        valg = rng.random()
        if valg < 0.30:      # opptrend
            mal = pris * rng.uniform(1.15, 1.6)
            c += _segment(rng, pris, mal, int(rng.integers(40, 120)), stoy)
        elif valg < 0.55:    # VCP: stadig grunnere kontraksjoner under en topp, så brudd
            topp = pris
            dybder = sorted(rng.uniform(0.03, 0.25, int(rng.integers(2, 5))), reverse=True)
            for dyp in dybder:
                c += _segment(rng, topp, topp * (1 - dyp), int(rng.integers(7, 15)), stoy * 0.5)
                c += _segment(rng, c[-1], topp * rng.uniform(0.97, 1.0), int(rng.integers(7, 15)), stoy * 0.5)
            c += _segment(rng, c[-1], topp * rng.uniform(1.0, 1.06), int(rng.integers(1, 3)), stoy * 0.3)
        elif valg < 0.75:    # 40D-base: sidelengs i 40+ dager, så brudd
            topp = pris
            bunn = topp * (1 - rng.uniform(0.06, 0.24))
            for _ in range(int(rng.integers(2, 4))):
                c += _segment(rng, c[-1] if c else topp, bunn * rng.uniform(1.0, 1.05), int(rng.integers(8, 16)), stoy)
                c += _segment(rng, c[-1], topp * rng.uniform(0.95, 0.995), int(rng.integers(8, 16)), stoy)
            c += _segment(rng, c[-1], topp * rng.uniform(1.0, 1.05), 1, stoy * 0.3)
        else:                # korreksjon
            mal = pris * rng.uniform(0.75, 0.95)
            c += _segment(rng, pris, mal, int(rng.integers(10, 40)), stoy)
        pris = c[-1]
    c = np.array(c[:n])

    o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, stoy * 0.5, n))
    # Gap ned noen dager (åpning godt under gårsdagens close), så stopp treffes på åpningen.
    gap = rng.random(n) < 0.03
    o = np.where(gap, np.r_[c[0], c[:-1]] * rng.uniform(0.88, 0.95, n), o)
    c = np.where(gap, o * rng.uniform(0.98, 1.03, n), c)
    spenn = np.abs(rng.normal(0, stoy * 1.2, (2, n)))
    h = np.maximum(o, c) * (1 + spenn[0])
    l = np.minimum(o, c) * (1 - spenn[1])
    # Volum: høyt på store oppdager (så noen brudd får volum, andre ikke) og tilfeldige topper.
    avk = np.r_[0, np.diff(np.log(c))]
    v = 400_000 * np.exp(rng.normal(0, 0.35, n) + np.clip(avk / stoy, -2, 6) * rng.uniform(0.15, 0.45))
    v *= np.where(rng.random(n) < 0.08, rng.uniform(2, 5, n), 1.0)
    # Noen aksjer er illikvide (snittomsetning under 500 000) i perioder.
    if seed % 5 == 0:
        v *= np.where(np.arange(n) % 300 < 100, 0.002, 1.0)
    v = np.maximum(1, np.round(v))
    idx = pd.bdate_range(start, periods=n, name="Date")
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v.astype(float)}, index=idx)
