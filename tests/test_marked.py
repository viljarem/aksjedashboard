"""Tester for markedshelse (Stockbee) i motor/marked.py."""
import numpy as np
import pandas as pd

from motor import marked


def _panel(trend, n=200, aksjer=30, oms=1e6):
    """aksjer som alle følger samme daglige trend, med litt støy; volum gir omsetning over kravet."""
    rng = np.random.default_rng(0)
    dager = pd.bdate_range("2024-01-01", periods=n)
    r = trend + rng.normal(0, 0.002, (n, aksjer))
    C = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=dager)
    V = oms / C
    return C, V


def test_sterk_oppgang_gir_bull():
    m = marked.beregn(*_panel(0.006))
    assert m["regime"].iloc[-1] == "G"
    assert m["uq"].iloc[-1] > m["dq"].iloc[-1]
    assert m["t2108"].iloc[-1] > 0.9


def test_sterkt_fall_gir_bear():
    m = marked.beregn(*_panel(-0.006))
    assert m["regime"].iloc[-1] == "R"
    assert m["dq"].iloc[-1] > m["uq"].iloc[-1]


def test_flatt_marked_gir_bear_som_i_arket():
    m = marked.beregn(*_panel(0.0))                      # ingen aksjer opp eller ned 25 %: uavgjort teller som BEAR
    assert m["uq"].iloc[-1] == m["dq"].iloc[-1] == 0
    assert m["regime"].iloc[-1] == "R"


def test_blandet_gir_hold():
    C1, V1 = _panel(0.006, aksjer=20)
    C2, V2 = _panel(-0.006, aksjer=10)
    C = pd.concat([C1, C2.set_axis(range(20, 30), axis=1)], axis=1)
    V = pd.concat([V1, V2.set_axis(range(20, 30), axis=1)], axis=1)
    C.iloc[-5:, :] = C.iloc[-6, :].to_numpy()             # flate siste dager, men hver tiende faller 5 % hver dag
    C.iloc[-5:, 20:] = C.iloc[-6, 20:].to_numpy() * np.cumprod([0.95] * 5)[:, None]
    m = marked.beregn(C, V)
    assert m["uq"].iloc[-1] > m["dq"].iloc[-1]
    assert m["r5"].iloc[-1] < 0.8
    assert m["regime"].iloc[-1] == "Y"


def test_illikvide_aksjer_teller_ikke():
    m = marked.beregn(*_panel(0.006, oms=100_000))
    assert (m["n"] == 0).all()
    assert m["regime"].iloc[-1] == "Y"


def test_fire_prosent_dag_telles():
    C, V = _panel(0.0)
    C.iloc[-1, :5] *= 1.05
    C.iloc[-1, 5:8] *= 0.95
    m = marked.beregn(C, V)
    assert m["u4"].iloc[-1] == 5 and m["d4"].iloc[-1] == 3


def test_json_er_kompakt():
    m = marked.beregn(*_panel(0.006))
    j = marked.til_json(m, lambda ts: int(ts.value // 86_400_000_000_000))
    assert len(j["d"]) == len(j["regime"]) == len(j["uq"])
    assert all(isinstance(x, int) for x in j["t2108"] if x is not None)
