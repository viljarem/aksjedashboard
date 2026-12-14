"""tradingview.py – hva som skal ligge i TradingView etter dagens kjøring.

    python -m bygg.tradingview app "K2 pivot STECH 100,00;K2 salg AFG 198,84;..."

Leser app/screener.json og app/d/ (skrevet av bygg.eksporter) og skriver JSON med
  lister:  de fire K2-watchlistene, symboler i ønsket rekkefølge
  opprett: alarmer som mangler (navn, symbol, pris, betingelse, melding)
  slett:   navn på eksisterende K2-alarmer som skal bort
Andre argument er navnene på de AKTIVE K2-alarmene som finnes nå, skilt med semikolon.
Bare endringer tas med, så en vanlig kveld blir det få kall mot TradingView.
Salgsalarmer flyttes først når nivået har endret seg mer enn 1 %.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path

NAER_PIVOT = 0.05      # pivot-alarm for setups maks 5 % under pivot
SALG_TOLERANSE = 0.01  # flytt salgsalarm når nivået har endret seg mer enn dette
OVER = 0.03


def kr(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def _tall(navn: str) -> float | None:
    m = re.search(r"(\d+(?:,\d+)?)\s*$", navn)
    return float(m.group(1).replace(",", ".")) if m else None


def plan(app: str, eksisterende: list[str]) -> dict:
    app = Path(app)
    s = json.loads((app / "screener.json").read_text())
    pakker, rader = s["pakker"], s["rader"]
    sym = lambda t: f"OSL:{t}"

    setups, pivoter = [], {}
    for r in rader:
        for k, typ, krav in (("vcp", "VCP-pivot", "1,4×"), ("d40", "40D-motstand", "3×")):
            w = r.get(k)
            if r[k + "_status"] == 1 and w:
                setups.append((w["avstand"], r["t"]))
                if w["avstand"] <= NAER_PIVOT:
                    pivoter.setdefault((r["t"], w["pivot"]), []).append((typ, krav))
    naer = list(dict.fromkeys(t for _, t in sorted(setups)))
    ferske = [r["t"] for r in rader if 2 in (r["vcp_status"], r["d40_status"])]
    aapne = [r for r in rader if r.get("aapne")]
    lv = [r for r in rader if r.get("lv")]
    lister = {"K2 Nær brudd": [sym(t) for t in naer], "K2 Kjøpbar": [sym(t) for t in ferske],
              "K2 Åpne": [sym(r["t"]) for r in aapne], "K2 Uten volum": [sym(r["t"]) for r in lv]}

    onsket = []
    for (t, piv), typer in pivoter.items():
        hva = " og ".join(x[0] for x in typer)
        krav = ", ".join(f"{x[0].split('-')[0]} {x[1]}" for x in typer)
        onsket.append({"navn": f"K2 pivot {t} {kr(piv)}", "symbol": sym(t), "pris": piv, "betingelse": "cross_up",
                       "melding": f"{t} krysser {hva} {kr(piv)}. Sjekk volum (krav {krav} snitt) før kjøp, maks {kr(piv * (1 + OVER))}."})
    for r in aapne:
        c = json.loads((app / "d" / f"{pakker[r['t']]:02d}.json").read_text())[r["t"]]["c"]
        sma = sum(c[-50:]) / 50 if len(c) >= 50 else 0
        stopp = max(a["stopp"] for a in r["aapne"])
        nivaa = round(max(sma, stopp), 2)
        tekst = (f"{r['t']} under salgsnivå {kr(nivaa)} (SMA50). K2 selger ved close under SMA50 eller stopp {kr(stopp)}."
                 if sma > stopp else f"{r['t']} under stopp {kr(nivaa)}. K2 selger når Low treffer stoppen.")
        onsket.append({"navn": f"K2 salg {r['t']} {kr(nivaa)}", "symbol": sym(r["t"]), "pris": nivaa,
                       "betingelse": "cross_down", "melding": tekst})
    for r in lv:
        for x in r["lv"]:
            onsket.append({"navn": f"K2 uten volum {r['t']} {kr(x['pivot'])}", "symbol": sym(r["t"]), "pris": x["pivot"],
                           "betingelse": "cross_down",
                           "melding": f"{r['t']} brøt {x['type']}-pivot {kr(x['pivot'])} uten nok volum og faller nå tilbake under pivot. Følges ikke lenger."})

    finnes = [n.strip() for n in eksisterende if n.strip()]
    behold = set()
    for a in onsket:
        if a["navn"] in finnes:
            behold.add(a["navn"]); a["finnes"] = True
        elif a["navn"].startswith("K2 salg "):
            prefiks = " ".join(a["navn"].split()[:3]) + " "
            for n in finnes:
                gml = _tall(n)
                if n.startswith(prefiks) and gml and abs(a["pris"] / gml - 1) <= SALG_TOLERANSE:
                    behold.add(n); a["finnes"] = True
    opprett = [{k: v for k, v in a.items() if k != "finnes"} for a in onsket if not a.get("finnes")]
    slett = [n for n in finnes if n not in behold]
    return {"siste_handelsdag": s["meta"]["siste_handelsdag"], "lister": lister, "opprett": opprett, "slett": slett,
            "antall_alarmer_etterpaa": len(onsket)}


if __name__ == "__main__":
    eks = sys.argv[2].split(";") if len(sys.argv) > 2 else []
    print(json.dumps(plan(sys.argv[1] if len(sys.argv) > 1 else "app", eks), ensure_ascii=False, indent=1))
