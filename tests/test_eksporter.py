"""bygg/eksporter.py på en liten falsk kurs-data-mappe, med og uten OSEBX."""
from __future__ import annotations
import json, sys
import pandas as pd
import pytest

from bygg import eksporter
from tests.kursgenerator import lag_kurser


def _kursdata(rot, tickere: dict[str, pd.DataFrame]):
    """Lager en mappe som ligner kurs-data: kursdata.les_priser, status.json og tickere.csv."""
    deler = []
    for t, d in tickere.items():
        d = d.reset_index()
        d["Ticker"] = t
        d["Dividends"] = 0.0
        d["Splits"] = 0.0
        deler.append(d)
    pd.concat(deler).to_parquet(rot / "priser.parquet")
    (rot / "kursdata.py").write_text(
        "import pandas as pd, pathlib\n"
        "def les_priser(marked):\n"
        "    return pd.read_parquet(pathlib.Path(__file__).with_name('priser.parquet'))\n")
    (rot / "data/oslo").mkdir(parents=True)
    (rot / "data/oslo/status.json").write_text(json.dumps({"kjort": "2026-12-14T19:30", "dekning": 1.0, "komplett": True}))
    pd.DataFrame({"ticker": [t for t in tickere if t != eksporter.INDEKS],
                  "navn": ["AKSJE " + t for t in tickere if t != eksporter.INDEKS],
                  "aktiv": 1, "marked": "XOSL"}).to_csv(rot / "data/oslo/tickere.csv", index=False)


@pytest.fixture
def kjor(tmp_path, monkeypatch):
    def _kjor(tickere):
        rot, ut = tmp_path / "kurs-data", tmp_path / "app"
        rot.mkdir()
        _kursdata(rot, tickere)
        monkeypatch.delitem(sys.modules, "kursdata", raising=False)
        monkeypatch.setattr(sys, "path", list(sys.path))
        eksporter.main(str(rot), str(ut))
        return json.loads((ut / "screener.json").read_text()), ut
    return _kjor


def _aksjer():
    return {f"A{i}.OL": lag_kurser(i, n=400) for i in range(3)}


def test_eksport_med_osebx(kjor):
    t = _aksjer()
    t[eksporter.INDEKS] = lag_kurser(99, n=400)
    s, ut = kjor(t)
    ix = s["meta"]["indeks"]
    assert ix is not None and len(ix["serie"]) == 400   # hele historikken, for periodevalget på dashbordet
    assert ix["close"] == eksporter._r(t[eksporter.INDEKS]["Close"].iloc[-1], 6)
    assert len(s["rader"]) == 3
    assert "OSEBX" in s["pakker"]
    assert len(list((ut / "d").glob("*.json"))) == eksporter.ANTALL_PAKKER


def test_eksport_uten_osebx(kjor, capsys):
    """Før: NameError fordi `indeks` aldri ble satt når OSEBX manglet."""
    s, _ = kjor(_aksjer())
    assert s["meta"]["indeks"] is None
    assert len(s["rader"]) == 3
    assert "OSEBX" not in s["pakker"]
    assert "OSEBX.OL mangler" in capsys.readouterr().err


def test_eksport_med_bare_en_dag_osebx(kjor):
    t = _aksjer()
    t[eksporter.INDEKS] = lag_kurser(99, n=400).iloc[-1:]
    s, _ = kjor(t)
    assert s["meta"]["indeks"] is None
