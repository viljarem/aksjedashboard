"""Indikatorer per ticker. Alt er "as-of" dagens close (ingen framtidsdata)."""
from __future__ import annotations
import numpy as np
import pandas as pd
from . import parametre as P


def rs_rating(df: pd.DataFrame) -> pd.Series:
    """IBD-RS (1-99) per (dato, ticker): vektet 3/6/9/12 mnd avkastning, persentil per dato."""
    g = df.groupby("Ticker")["Close"]
    score = 0.0
    for p, w in zip(P.RS_PERIODER, P.RS_VEKTER):
        score = score + w * (df["Close"] / g.shift(p) - 1)
    score = pd.Series(score, index=df.index)
    rank = score.groupby(df["Date"]).rank(pct=True)
    return (rank * 98 + 1).where(score.notna())


def forbered(d: pd.DataFrame) -> pd.DataFrame:
    """d: én ticker, indeksert på dato, med Open/High/Low/Close/Volume (+ RS)."""
    d = d.copy()
    c, v = d["Close"], d["Volume"]
    for p in (50, 150, 200):
        d[f"SMA{p}"] = c.rolling(p).mean()
    d["Hi52"] = d["High"].rolling(P.VINDU_52U).max()   # som ta.highest i Pine: krever 252 dager
    d["Lo52"] = d["Low"].rolling(P.VINDU_52U).min()
    d["Vsnitt50"] = v.rolling(50).mean().shift(1)   # som ta.sma(volume, 50)[1]
    d["Omsetning20"] = (c * v).rolling(20).mean()
    d["Mot40"] = d["High"].rolling(P.LEN40).max().shift(1)
    d["Lav40"] = d["Low"].rolling(P.LEN40).min().shift(1)
    d["Lav40Naa"] = d["Low"].rolling(P.LEN40).min()
    s50, s150, s200 = d["SMA50"], d["SMA150"], d["SMA200"]
    krit = np.vstack([
        ((c > s150) & (c > s200)).to_numpy(),
        (s150 > s200).to_numpy(),
        (s200 > s200.shift(P.SMA200_STIGNING)).to_numpy(),
        ((s50 > s150) & (s150 > s200)).to_numpy(),
        (c > s50).to_numpy(),
        (c >= d["Lo52"] * 1.30).to_numpy(),
        (c >= d["Hi52"] * 0.75).to_numpy(),
    ])
    d["TT"] = krit.sum(axis=0)
    d.attrs["tt_krit"] = krit[:, -1].tolist()
    return d
