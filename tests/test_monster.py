"""Tester for mønstrene i motor/stage.py og motor/kopp.py på syntetiske kurser."""
import numpy as np

from motor import kopp, stage


# ---------- stage ----------

def _sti(*deler):
    """Lineære deler: (dager, sluttkurs) fra 100."""
    ut = [100.0]
    for d, slutt in deler:
        ut += list(np.linspace(ut[-1], slutt, d + 1)[1:])
    return np.array(ut)


def test_stage_for_kort_historikk_gir_null():
    st = stage.stadier(np.linspace(100, 120, 100))
    assert (st == 0).all()


def test_stage_opptrend_blir_stage_2_og_nedtrend_stage_4():
    c = _sti((250, 100), (250, 250), (250, 120))          # flat, opp, ned
    st = stage.stadier(c)
    assert st[499] == 2
    assert st[-1] == 4
    seg = [s for _, s in stage.segmenter(st)]
    assert 2 in seg and 4 in seg
    assert seg.index(2) < seg.index(4)


def test_stage_bytter_ikke_på_kort_hakk():
    c = _sti((200, 100), (200, 200))
    c[330:334] *= 0.9                                     # fire dårlige dager i opptrenden
    st = stage.stadier(c)
    assert (st[300:] == 2).all()


def test_segmenter_slaar_sammen_like_dager():
    st = np.array([0, 0, 1, 1, 2, 2, 2, 4], dtype=np.int8)
    assert stage.segmenter(st) == [(2, 1), (4, 2), (7, 4)]


# ---------- kopp og hank ----------

def _kopp(hank=15, brudd_vol=2.0, etter=40, dyp=0.25):
    """Opptrend, rund kopp, hank og brudd. Returnerer (c, indeks for bruddet)."""
    opp = np.linspace(60, 100, 80)
    t = np.linspace(0, np.pi, 110)
    koppen = 100 - dyp * 100 * np.sin(t) ** 1.5           # rund bunn
    koppen = koppen * np.linspace(1, 0.98, 110)           # høyre kant litt lavere enn venstre
    hanken = np.linspace(koppen[-1], koppen[-1] * 0.95, hank)
    brudd = [koppen[-1] * 1.02]
    videre = np.linspace(brudd[0], brudd[0] * 1.2, etter)
    c = np.concatenate([opp, koppen[1:], hanken, brudd, videre])
    return c, len(opp) + len(koppen) - 1 + hank, brudd_vol


def _kjor(c, i_brudd=None, brudd_vol=2.0):
    n = len(c)
    v = np.full(n, 1e6)
    if i_brudd is not None and i_brudd < n:
        v[i_brudd] = brudd_vol * 1e6
    return kopp.finn(c, c * 1.004, c * 0.996, c, v, np.full(n, 1e6), np.full(n, 5e7), c * 0.8)


def test_kopp_med_brudd_og_kjopssignal():
    c, ib, bv = _kopp()
    r = _kjor(c, ib, bv)
    brudd = [m for m in r["monstre"] if m["utfall"] == "brudd"]
    assert len(brudd) == 1
    m = brudd[0]
    assert m["brudd"] == ib
    assert 0.2 < m["dyp"] < 0.3
    assert m["signal"] is True
    assert m["stopp"] >= c[ib] * (1 - kopp.MAKS_STOP) - 1e-9
    assert r["handler"] and r["handler"][0]["inn_i"] == ib


def test_kopp_uten_volum_gir_brudd_uten_signal():
    c, ib, _ = _kopp()
    m = [m for m in _kjor(c, ib, 1.0)["monstre"] if m["utfall"] == "brudd"][0]
    assert m["signal"] is False
    assert "volum" in m["grunn"]
    assert "handel" not in m


def test_kopp_som_pagaar_gir_status_klar():
    c, ib, _ = _kopp()
    naa = _kjor(c[:ib])["naa"]                            # kuttet før bruddet: hanken er ferdig
    assert naa is not None and naa["utfall"] == "aktiv"
    assert naa["status"] == 3
    assert abs(naa["pivot"] - max(c[150:ib]) * 1.004) < 1e-6


def test_kopp_paa_hoyre_side_gir_status_1():
    c, _, _ = _kopp()
    b = 80 + int(np.argmin(c[80:190]))
    midt = (c[b] + 100) / 2
    kutt = next(i for i in range(b, 190) if c[i] >= midt) + 3   # over midten, under høyre kant
    assert c[kutt - 1] * 1.004 < 100 * 1.004 * kopp.HOYRE_MIN
    naa = _kjor(c[:kutt])["naa"]
    assert naa is not None and naa["status"] == 1


def test_for_dyp_kopp_er_ikke_kopp():
    c, ib, bv = _kopp(dyp=0.45)
    assert not _kjor(c, ib, bv)["monstre"]


def test_for_lang_hank_feiler():
    c, ib, bv = _kopp(hank=40)
    utfall = [m["utfall"] for m in _kjor(c, ib, bv)["monstre"]]
    assert "brudd" not in utfall


def test_v_bunn_er_ikke_kopp():
    opp = np.linspace(60, 100, 80)
    v_kopp = np.concatenate([np.linspace(100, 96, 50), np.linspace(96, 75, 5)[1:],
                             np.linspace(75, 95, 5)[1:], np.linspace(95, 98, 50)[1:]])   # skarp V
    hanken = np.linspace(98, 94, 15)
    c = np.concatenate([opp, v_kopp[1:], hanken, [100.5], np.linspace(100.5, 115, 30)])
    ib = len(opp) + len(v_kopp) - 1 + 15
    assert not [m for m in _kjor(c, ib)["monstre"] if m["utfall"] == "brudd"]


def test_kopp_paa_ny_topp_av_hoyre_side_er_ikke_hank():
    c, ib, _ = _kopp()
    r = int(np.argmax(c[150:ib])) + 150                   # høyre kant
    naa = _kjor(c[:r + 1])["naa"]
    assert naa is not None and naa["status"] == 1
    assert naa.get("hank_d") is None
