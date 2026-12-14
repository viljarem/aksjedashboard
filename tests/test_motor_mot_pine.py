"""Motoren (motor/) skal gi de samme signalene som Pine-scriptet breakout_40d_vcp.pine v1.1.2.

Fasiten er tests/pine_referanse.py, en linje-for-linje-oversettelse av Pine-scriptet.
Begge kjøres på syntetiske kurser (tests/kursgenerator.py) som gir mange brudd, brudd
uten volum, setups og exits, og alt sammenlignes: handler, brudd uten volum, status
per dag og tilstanden på siste dag.
"""
from __future__ import annotations
import math
import pytest

from motor import indikatorer, k2, parametre as P
from tests import pine_referanse as ref
from tests.kursgenerator import lag_kurser

SEEDS = range(40)
TOL = 1e-9


def _kjor_begge(d):
    m = k2.kjor(indikatorer.forbered(d))
    r = ref.kjor(*(d[k].tolist() for k in ("Open", "High", "Low", "Close", "Volume")))
    return m, r


def _lik(a, b) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, float) or isinstance(b, float):
        if math.isnan(a) or math.isnan(b):
            return math.isnan(a) and math.isnan(b)
        return math.isclose(a, b, rel_tol=TOL, abs_tol=TOL)
    return a == b


def _sjekk(navn, m: dict, r: dict, felt):
    for f in felt:
        assert _lik(m[f], r[f]), f"{navn}: {f} er {m[f]} i motoren, men {r[f]} i Pine"


@pytest.fixture(scope="module")
def kjoringer():
    ut = {}
    for s in SEEDS:
        d = lag_kurser(s)
        ut[s] = (d,) + _kjor_begge(d)
    return ut


def test_konstantene_er_like_som_i_pine():
    assert P.REGELSETT == "K2"
    par = [(P.LEN40, ref.LEN40), (P.VOLFAK40, ref.VOLFAK40), (P.DYBDE40, ref.DYBDE40_PCT / 100),
           (P.OVER, ref.OVER_PCT / 100), (P.NAER40, ref.NAER40_PCT / 100), (P.VCP_LOOK, ref.VCP_LOOK),
           (P.SVING, ref.SVING_V), (P.STOY, ref.STOY_PCT / 100), (P.TOL, ref.TOL_F), (P.MIN_K, ref.MIN_K),
           (P.MAKS_K, ref.MAKS_K), (P.SISTE_MAKS, ref.SISTE_MAKS / 100), (P.UNDER_MAKS, ref.UNDER_MAKS / 100),
           (P.MIN_TT, ref.MIN_TT), (P.VOLFAK, ref.VOLFAK), (P.MIN_OMS, ref.MIN_OMS),
           (P.MAKS_STOP, ref.MAKS_STOP / 100), (P.FERSK_D, ref.FERSK_D), (P.STATUS_D, ref.STATUS_D),
           (P.LV_DAGER, ref.LV_DAGER)]
    for motor_verdi, pine_verdi in par:
        assert math.isclose(motor_verdi, pine_verdi)


def test_testdataene_dekker_alle_situasjoner(kjoringer):
    """Vakt mot at generatoren endres så testene ikke lenger prøver noe."""
    handler = [p for _, m, _ in kjoringer.values() for p in m["handler"]]
    lavvol = [x for _, m, _ in kjoringer.values() for x in m["lavvol"]]
    assert sum(p["type"] == "40D" for p in handler) >= 20
    assert sum(p["type"] == "VCP" for p in handler) >= 20
    assert sum(p.get("grunn") == "stopp" for p in handler) >= 10
    assert sum(p.get("grunn") == "close < SMA50" for p in handler) >= 10
    assert sum(x["type"] == "40D" for x in lavvol) >= 20
    assert sum(x["type"] == "VCP" for x in lavvol) >= 10
    assert sum(x["vol_i"] is not None for x in lavvol) >= 5
    # stopp truffet på en åpning under stoppen (salg på åpning, ikke på stoppen)
    assert sum(p.get("grunn") == "stopp" and p["ut"] < p["stopp"] for p in handler) >= 3


@pytest.mark.parametrize("seed", SEEDS)
def test_handler_er_like(kjoringer, seed):
    _, m, r = kjoringer[seed]
    assert [(p["type"], p["inn_i"]) for p in m["handler"]] == [(p["type"], p["inn_i"]) for p in r["handler"]]
    for pm, pr in zip(m["handler"], r["handler"]):
        _sjekk(f"handel {pm['type']} dag {pm['inn_i']}", pm, pr, ("inn", "stopp", "pivot", "tt", "ut_i"))
        if pm["ut_i"] is not None:
            _sjekk(f"handel {pm['type']} dag {pm['inn_i']}", pm, pr, ("ut", "grunn"))
        if pm["type"] == "VCP":
            assert pm["punkter"] == pr["punkter"]


@pytest.mark.parametrize("seed", SEEDS)
def test_brudd_uten_volum_er_like(kjoringer, seed):
    _, m, r = kjoringer[seed]
    assert [(x["type"], x["i"]) for x in m["lavvol"]] == [(x["type"], x["i"]) for x in r["lavvol"]]
    for xm, xr in zip(m["lavvol"], r["lavvol"]):
        _sjekk(f"brudd uten volum {xm['type']} dag {xm['i']}", xm, xr, ("pivot", "stopp", "vr0", "krav", "vol_i", "vol_vr"))


@pytest.mark.parametrize("seed", SEEDS)
def test_tilstand_siste_dag_er_lik(kjoringer, seed):
    _, m, r = kjoringer[seed]
    nm, nr = m["naa"], r["naa"]
    _sjekk("nå", nm, nr, ("tt", "likvid", "vcp_status", "d40_status"))
    assert (nm["vcp"] is None) == (nr["vcp"] is None)
    if nm["vcp"]:
        _sjekk("VCP nå", nm["vcp"], nr["vcp"], ("pivot", "pivot_i", "stopp", "avstand", "antall", "siste", "setup"))
        assert nm["vcp"]["punkter"] == nr["vcp"]["punkter"]
    assert (nm["d40"] is None) == (nr["d40"] is None)
    if nm["d40"]:
        _sjekk("40D nå", nm["d40"], nr["d40"], ("pivot", "stopp", "avstand", "dybde", "setup"))
    for key in ("vcp_brudd", "d40_brudd"):
        assert (nm[key] is None) == (nr[key] is None), key
        if nm[key]:
            _sjekk(key, nm[key], nr[key], ("i", "pivot", "stopp", "signal", "grunn"))
    assert len(nm["lv"]) == len(nr["lv"])
    for xm, xr in zip(nm["lv"], nr["lv"]):
        _sjekk("brudd uten volum nå", xm, xr, ("type", "i", "pivot", "stopp", "vr0", "beste", "voldag", "dag"))
    assert [(p["type"], p["inn_i"]) for p in nm["aapne"]] == [(p["type"], p["inn_i"]) for p in nr["aapne"]]


@pytest.mark.parametrize("seed", range(0, 40, 2))
def test_status_hver_dag_er_lik(kjoringer, seed):
    """Motoren regner status bare for siste dag. Kjør den på historikken fram til en rekke
    dager (alle dager rundt brudd og exits, pluss et utvalg ellers) og sammenlign med
    Pine, som regner status hver dag."""
    d, _, r = kjoringer[seed]
    n = len(d)
    hendelser = {p["inn_i"] for p in r["handler"]} | {p["ut_i"] for p in r["handler"] if p["ut_i"]} \
        | {x["i"] for x in r["lavvol"]}
    dager = {i + k for i in hendelser for k in (-1, 0, 1, 3, 4, 5, 6, 21)} | set(range(300, n, 37))
    for i in sorted(x for x in dager if 300 <= x < n):
        naa = k2.kjor(indikatorer.forbered(d.iloc[:i + 1]))["naa"]
        pb = r["per_bar"][i]
        assert (naa["vcp_status"], naa["d40_status"]) == (pb["vcp_status"], pb["d40_status"]), f"dag {i}"
        assert naa["tt"] == pb["tt"], f"dag {i}"
        vcp_setup = bool(naa["vcp"] and naa["vcp"]["setup"])
        d40_setup = bool(naa["d40"] and naa["d40"]["setup"])
        assert vcp_setup == (pb["vcp_setup"] and not any(p["type"] == "VCP" for p in naa["aapne"])), f"dag {i}"
        assert d40_setup == pb["setup40"], f"dag {i}"
        assert [(x["type"], x["i"], x["voldag"]) for x in naa["lv"]] == pb["lv"], f"dag {i}"


@pytest.mark.xfail(strict=True, reason=(
    "Kjent avvik: Pine krever 252 dager for 52-ukers høy/lav (ta.highest/lowest) og 50 dager "
    "for volumsnittet, mens motoren bruker min_periods=200 og 10. Nylig børsnoterte aksjer kan "
    "derfor få trend template 6/7 og signaler i motoren 200–251 dager etter notering, før Pine "
    "gir dem. Fjern xfail når motor/indikatorer.py er rettet."))
def test_oppvarming_er_lik_for_nye_aksjer():
    avvik = []
    for seed in range(40):
        d = lag_kurser(seed, n=420, nedtrend_forst=False)
        m, r = _kjor_begge(d)
        if [(p["type"], p["inn_i"]) for p in m["handler"]] != [(p["type"], p["inn_i"]) for p in r["handler"]]:
            avvik.append(seed)
    assert not avvik, f"ulike handler for seed {avvik}"
