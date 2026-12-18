"""eksporter.py – kjører motoren på kurs-data og skriver filene appen leser.

    python -m bygg.eksporter <sti til kurs-data> <utmappe>

Skriver <ut>/screener.json (én rad per aktiv aksje + markedsoversikt) og
<ut>/d/00.json … 23.json (pakker med kurser, handler, brudd uten volum og setups per aksje).
Kursene er kun splittjustert, som TradingView.
"""
from __future__ import annotations
import json, math, sys
from pathlib import Path
import numpy as np
import pandas as pd

from motor import indikatorer, k2, kopp, marked, stage, parametre as P

INDEKS = "OSEBX.OL"
# Gammel ticker -> ny ticker. Cadeler flyttet til Storbritannia (aksjebytte 1:1) og fikk ny ticker 6.11.2026.
TICKERBYTTER = {"CADLR.OL": "CDLR.OL"}
ANTALL_PAKKER = 24


def _r(x, sig=5):
    """Avrund til et fornuftig antall sifre; NaN -> None."""
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    x = float(x)
    if x == 0:
        return 0
    dec = max(0, min(4, sig - 1 - int(math.floor(math.log10(abs(x))))))
    y = round(x, dec)
    return int(y) if y == int(y) and abs(y) < 1e15 else y


def _filterfelt(d):
    """Tall til «Eget filter» i screeneren, per siste dag. RSI, ATR og EMA regnes som i chartet i appen."""
    c = d["Close"].to_numpy(float); h = d["High"].to_numpy(float); lo = d["Low"].to_numpy(float); n = len(c); sc = c[-1]
    sma = lambda p: _r(c[-p:].mean(), 6) if n >= p else None
    avk = lambda p: _r(sc / c[-1 - p] - 1, 4) if n > p else None
    ema, s, k = None, 0.0, 2 / 22                         # EMA 21, startet med SMA som i appen
    for i, x in enumerate(c):
        if ema is None:
            s += x
            if i >= 20: ema = s / 21
        else:
            ema = x * k + ema * (1 - k)
    opp = ned = a = 0.0; rsi = atr = None                 # Wilder 14, som rsi() og atrPst() i appen
    for i in range(1, n):
        dd = c[i] - c[i - 1]; u, v = max(dd, 0.0), max(-dd, 0.0)
        tr = max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1]))
        if i <= 14: opp += u / 14; ned += v / 14; a += tr / 14
        else: opp = (opp * 13 + u) / 14; ned = (ned * 13 + v) / 14; a = (a * 13 + tr) / 14
    if n > 14:
        rsi = 100.0 if ned == 0 else 100 - 100 / (1 + opp / ned); atr = a / sc
    aar = d.index[-1].year; fjor = d["Close"][d.index.year < aar]
    r = np.diff(np.log(c[-21:])) if n > 21 else None
    return {
        "s10": sma(10), "s20": sma(20), "s50": sma(50), "s100": sma(100), "s150": sma(150), "s200": sma(200),
        "e21": _r(ema, 6) if ema is not None else None,
        "hi52": _r(d["High"].iloc[-252:].max(), 6), "lo52": _r(d["Low"].iloc[-252:].min(), 6),
        "r3m": avk(63), "r6m": avk(126), "r1y": avk(252),
        "ytd": _r(sc / float(fjor.iloc[-1]) - 1, 4) if len(fjor) else None,
        "rsi": _r(rsi, 3), "atr": _r(atr, 3), "volat": _r(r.std(ddof=1) * math.sqrt(252), 3) if r is not None else None,
    }


def _kopp_status(m):
    """0 ingen, 1 høyre side, 2 hank dannes, 3 klar ved pivot, 4 ferskt brudd (kjøpssignal)."""
    if not m: return 0
    return 4 if m["utfall"] == "brudd" else m.get("status", 0)


def _kopp_avst(m, close):
    """Hvor langt kursen er under pivot (andel av kursen); negativ = over pivot."""
    return _r((m["pivot"] - close) / close, 3) if m and m.get("pivot") else None


def _kopp_ut(m, dg):
    """Ett kopp og hank-mønster til kursfilen (datoer som dagnummer)."""
    u = {"p": dg(m["p"]), "b": dg(m["b"]), "r": dg(m["r"]) if m["r"] is not None else None, "slutt": dg(m["slutt"]),
         "topp": _r(m["topp"], 6), "bunn": _r(m["bunn"], 6), "hank_lav": _r(m["hank_lav"], 6) if m["hank_lav"] else None,
         "utfall": m["utfall"], "dyp": _r(m["dyp"], 3)}
    for k in ("pivot", "stopp"):
        if m.get(k) is not None: u[k] = _r(m[k], 6)
    for k in ("status", "hank_d", "signal", "grunn", "tt"):
        if m.get(k) is not None: u[k] = m[k]
    if m.get("rvol") is not None: u["rvol"] = _r(m["rvol"], 3)
    if m.get("brudd") is not None: u["brudd"] = dg(m["brudd"])
    hd = m.get("handel")
    if hd:
        u["handel"] = {"inn_d": dg(hd["inn_i"]), "inn": _r(hd["inn"], 6), "stopp": _r(hd["stopp"], 6),
                       "ut_d": dg(hd["ut_i"]), "ut": _r(hd["ut"], 6), "grunn": hd["grunn"],
                       "pct": _r(hd["pct"], 4), "R": _r(hd["R"], 3)}
    return u


def _pris(a):
    return [_r(x, 6) for x in a]


def _dag(ts) -> int:
    return int(pd.Timestamp(ts).value // 86_400_000_000_000)


def _indeks(c: pd.Series) -> dict | None:
    """Indekskortet på dashbordet. None hvis det er for få kurser til å regne endring."""
    if len(c) < 2:
        return None
    return {"close": _r(c.iloc[-1], 6), "endring": _r(c.iloc[-1] / c.iloc[-2] - 1, 3),
            "serie": [[_dag(x), _r(y, 6)] for x, y in c.items()],
            "over_sma50": bool(c.iloc[-1] > c.rolling(50).mean().iloc[-1]),
            "over_sma200": bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1])}


def main(kursdata: str, ut: str):
    sys.path.insert(0, kursdata)
    from kursdata import les_priser
    rot = Path(kursdata); utm = Path(ut); (utm / "d").mkdir(parents=True, exist_ok=True)
    status = json.loads((rot / "data/oslo/status.json").read_text())
    reg = pd.read_csv(rot / "data/oslo/tickere.csv").set_index("ticker")

    df = les_priser("oslo").drop(columns=["Dividends", "Splits"])
    # Tickerbytter der aksjene ble byttet 1:1: historikken skjøtes på den nye tickeren.
    df["Ticker"] = df["Ticker"].replace(TICKERBYTTER)
    df = df.dropna(subset=["Close", "High", "Low", "Open"])
    df = df[(df["Close"] > 0) & (df["High"] >= df["Low"]) & (df["Volume"] > 0)]
    df = df.sort_values(["Ticker", "Date"]).drop_duplicates(["Ticker", "Date"]).reset_index(drop=True)
    aksjer = df[df["Ticker"] != INDEKS].copy()
    aksjer["RS"] = indikatorer.rs_rating(aksjer)
    siste = df["Date"].max()

    rader, filer, n_handler = [], {}, 0
    indeks = None   # blir None hvis OSEBX mangler i kursdataene; appen viser da ikke indekskortet
    for t, g in df.groupby("Ticker", sort=True):
        g = g.set_index("Date").drop(columns="Ticker")
        er_indeks = t == INDEKS
        kort = t.replace(".OL", "")
        navn = str(reg.loc[t, "navn"]).title() if t in reg.index else kort
        dager = [_dag(x) for x in g.index]
        fil = {"t": kort, "navn": "Oslo Børs hovedindeks" if er_indeks else navn, "d": dager,
               "o": _pris(g["Open"]), "h": _pris(g["High"]), "l": _pris(g["Low"]), "c": _pris(g["Close"]),
               "v": [int(x) for x in g["Volume"]]}
        filer[kort] = fil
        if er_indeks or len(g) < 60:
            if er_indeks:
                indeks = _indeks(g["Close"])
            continue
        if "RS" not in g:
            g["RS"] = aksjer.loc[aksjer["Ticker"] == t, "RS"].to_numpy()
        d = indikatorer.forbered(g)
        res = k2.kjor(d)
        naa = res["naa"]
        dg = lambda i: dager[i] if i is not None and 0 <= i < len(dager) else None

        handler = []
        for p in res["handler"]:
            hd = {"type": p["type"], "inn_d": dg(p["inn_i"]), "inn": _r(p["inn"], 6), "stopp": _r(p["stopp"], 6),
                  "pivot": _r(p["pivot"], 6), "rvol": _r(p["rvol"], 3), "tt": p["tt"]}
            if p["type"] == "40D":
                hd["base"] = [dg(max(0, p["base"][0])), _r(p["base"][1], 6), _r(p["base"][2], 6)]
            else:
                hd["punkter"] = [[dg(i), _r(x, 6)] for i, x in p["punkter"]]
                hd["pivot_d"] = dg(p["pivot_i"])
            if p["ut_i"] is not None:
                hd.update(ut_d=dg(p["ut_i"]), ut=_r(p["ut"], 6), grunn=p["grunn"], pct=_r(p["pct"], 4), R=_r(p["R"], 3))
            handler.append(hd)
        n_handler += len(handler)
        fil["handler"] = handler
        fil["lavvol"] = [{"type": x["type"], "d": dg(x["i"]), "pivot": _r(x["pivot"], 6), "stopp": _r(x["stopp"], 6),
                          "vr0": _r(x["vr0"], 3), "krav": x["krav"], "vol_d": dg(x["vol_i"]), "vol_vr": _r(x["vol_vr"], 3)}
                         for x in res["lavvol"]]
        nu = {}
        if naa["vcp"]:
            w = naa["vcp"]
            nu["vcp"] = {"pivot": _r(w["pivot"], 6), "pivot_d": dg(w["pivot_i"]), "stopp": _r(w["stopp"], 6),
                         "punkter": [[dg(i), _r(x, 6)] for i, x in w["punkter"]],
                         "dybder": [_r(x * 100, 3) for x in w["dybder"]], "setup": w["setup"]}
        if naa["d40"]:
            w = naa["d40"]
            nu["d40"] = {"pivot": _r(w["pivot"], 6), "stopp": _r(w["stopp"], 6), "fra_d": dg(max(0, w["fra_i"])),
                         "dybde": _r(w["dybde"] * 100, 3), "setup": w["setup"]}
        nu["lv"] = [{"type": x["type"], "d": dg(x["i"]), "pivot": _r(x["pivot"], 6), "stopp": _r(x["stopp"], 6),
                     "vr0": _r(x["vr0"], 3), "beste": _r(x["beste"], 3), "krav": x["krav"],
                     "voldag": x["voldag"], "dag": x["dag"]} for x in naa["lv"]]
        fil["naa"] = nu

        # --- mønstre til informasjon (ikke K2): Weinstein-stadier og kopp og hank ---
        st = stage.stadier(d["Close"].to_numpy(float)); seg = stage.segmenter(st)
        fil["stage"] = [[dager[i], s] for i, s in seg]
        kh = kopp.finn(d["Open"], d["High"], d["Low"], d["Close"], d["Volume"], d["Vsnitt50"], d["Omsetning20"], d["SMA50"], d["TT"].to_numpy())
        fil["kopp"] = [_kopp_ut(m, dg) for m in kh["monstre"]]

        # --- rad til screeneren: bare aksjer som fortsatt handles ---
        aktiv = (t not in reg.index or int(reg.loc[t, "aktiv"]) == 1) and g.index[-1] >= siste - pd.Timedelta(days=10)
        if not aktiv:
            continue
        c = d["Close"]; siste_c = float(c.iloc[-1])
        vsn = d["Vsnitt50"].iloc[-1]
        aapne = naa["aapne"]
        lukkede = [p for p in res["handler"] if p["ut_i"] is not None]
        rad = {
            "t": kort, "navn": navn, "marked": str(reg.loc[t, "marked"]) if t in reg.index else "",
            "dato": dager[-1], "close": _r(siste_c, 6),
            "endring": _r(siste_c / float(c.iloc[-2]) - 1, 3),
            "uke": _r(siste_c / float(c.iloc[-6]) - 1, 3) if len(c) > 6 else None,
            "mnd": _r(siste_c / float(c.iloc[-22]) - 1, 3) if len(c) > 22 else None,
            "tt": naa["tt"], "krit": [bool(x) for x in d.attrs["tt_krit"]],
            "rs": _r(d["RS"].iloc[-1], 3), "rvol": _r(d["Volume"].iloc[-1] / vsn, 3) if vsn > 0 else None,
            "oms": _r(d["Omsetning20"].iloc[-1], 3),
            # snittvolum 50 dager til og med siste dag: grunnlaget for neste dags relative volum (live i appen)
            "vsn": _r(d["Volume"].iloc[-50:].mean(), 0) if len(d) >= 50 else None,
            "x": {**_filterfelt(d), "stage": int(st[-1]) or None,
                  "stage_d": len(st) - 1 - seg[-1][0] if seg else None,
                  "kopp": _kopp_status(kh["naa"]), "kopp_avst": _kopp_avst(kh["naa"], siste_c)},
            "fra_hoy": _r(siste_c / d["Hi52"].iloc[-1] - 1, 3), "fra_lav": _r(siste_c / d["Lo52"].iloc[-1] - 1, 3),
            "sma50": _r(siste_c / d["SMA50"].iloc[-1] - 1, 3), "sma200": _r(siste_c / d["SMA200"].iloc[-1] - 1, 3),
            "vcp_status": naa["vcp_status"], "d40_status": naa["d40_status"],
            "spark": [_r(x, 4) for x in c.iloc[-60:]],
            "n_handler": len(lukkede),
            "snitt_R": _r(float(np.mean([p["R"] for p in lukkede])), 3) if lukkede else None,
        }
        for key in ("vcp", "d40"):
            w, br, st = naa[key], naa[key + "_brudd"], naa[key + "_status"]
            if st == 1 and w:
                rad[key] = {"pivot": _r(w["pivot"], 6), "stopp": _r(w["stopp"], 6), "avstand": _r(w["avstand"], 3)}
                if key == "vcp":
                    rad[key].update(antall=w["antall"], siste=_r(w["siste"], 3),
                                    dybder=[_r(x * 100, 3) for x in w["dybder"]])
                else:
                    rad[key].update(dybde=_r(w["dybde"], 3))
            elif st > 1 and br:
                rad[key] = {"pivot": _r(br["pivot"], 6), "stopp": _r(br["stopp"], 6),
                            "avstand": _r((br["pivot"] - siste_c) / br["pivot"], 3),
                            "brudd_d": dg(br["i"]), "dager": len(g) - 1 - br["i"],
                            "signal": br["signal"], "grunn": br["grunn"]}
        if aapne:
            rad["aapne"] = [{"type": p["type"], "inn_d": dg(p["inn_i"]), "inn": _r(p["inn"], 6),
                             "stopp": _r(p["stopp"], 6), "pct": _r(siste_c / p["inn"] - 1, 3),
                             "dager": len(g) - 1 - p["inn_i"]} for p in aapne]
        if naa["lv"]:
            rad["lv"] = [{"type": x["type"], "dag": x["dag"], "pivot": _r(x["pivot"], 6), "voldag": x["voldag"],
                          "andel": _r(max(x["vr0"], x["beste"] or 0) / x["krav"], 3)} for x in naa["lv"]]
        # Solgt siste handelsdag (til dashbordet)
        solgt = [p for p in lukkede if p["ut_i"] == len(g) - 1 and g.index[-1] == siste]
        if solgt:
            rad["solgt"] = [{"type": p["type"], "grunn": p["grunn"], "pct": _r(p["pct"], 3), "R": _r(p["R"], 3)} for p in solgt]
        if kh["naa"]:
            m = kh["naa"]
            rad["kopp"] = {"status": _kopp_status(m), "pivot": _r(m["pivot"], 6), "dyp": _r(m["dyp"], 3),
                           "uker": round(((m["r"] if m["r"] is not None else m["slutt"]) - m["p"]) / 5),
                           "hank_d": m.get("hank_d"), "stopp": _r(m.get("stopp") or m["hank_lav"], 6),
                           "avstand": _kopp_avst(m, siste_c), "signal": m.get("signal"), "grunn": m.get("grunn")}
        rader.append(rad)

    if indeks is None:
        print(f"Advarsel: {INDEKS} mangler i kursdataene, indekskortet blir tomt", file=sys.stderr)
    alle = pd.DataFrame(rader)
    likvide = alle[alle["oms"] >= P.MIN_OMS]
    meta = {
        "regelsett": P.REGELSETT, "siste_handelsdag": f"{siste:%Y-%m-%d}", "dato": _dag(siste),
        "kjort": status.get("kjort"), "dekning": status.get("dekning"), "komplett": status.get("komplett"),
        "antall": len(alle), "likvide": len(likvide),
        "tt7": int((likvide["tt"] == 7).sum()), "tt6": int((likvide["tt"] >= 6).sum()),
        "over_sma50": int((likvide["sma50"] > 0).sum()), "over_sma200": int((likvide["sma200"] > 0).sum()),
        "opp": int((likvide["endring"] > 0).sum()), "ned": int((likvide["endring"] < 0).sum()),
        "indeks": indeks, "handler_totalt": n_handler,
    }
    # Markedshelse (Stockbee) for hele historikken, regnet på de samme aksjene som resten av appen.
    C = aksjer.pivot(index="Date", columns="Ticker", values="Close").sort_index()
    V = aksjer.pivot(index="Date", columns="Ticker", values="Volume").reindex(C.index)
    meta["marked"] = marked.til_json(marked.beregn(C, V), _dag)
    # Kursfilene pakkes i ANTALL_PAKKER filer (ca. 12 aksjer i hver), så appen henter
    # én liten pakke per chart og publiseringen slipper å håndtere 300 småfiler.
    for gammel in (utm / "d").glob("*.json"):
        gammel.unlink()
    navn = sorted(filer)
    pakker = {}
    for nr in range(ANTALL_PAKKER):
        del_ = navn[nr * len(navn) // ANTALL_PAKKER:(nr + 1) * len(navn) // ANTALL_PAKKER]
        (utm / "d" / f"{nr:02d}.json").write_text(json.dumps({t: filer[t] for t in del_}, separators=(",", ":")))
        pakker.update({t: nr for t in del_})
    (utm / "screener.json").write_text(json.dumps({"meta": meta, "pakker": pakker, "rader": rader}, separators=(",", ":")))
    print(f"{len(rader)} aksjer, {n_handler} handler, siste handelsdag {siste:%Y-%m-%d}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "app")
