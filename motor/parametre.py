"""Regelsett K2. Samme konstanter som tradingview/breakout_40d_vcp.pine v1.1.2 i kurs-data.
Endres bare ved nytt regelsett (K3 ...), så app, Pine og backtest viser de samme signalene."""
REGELSETT = "K2"
LEN40 = 40            # 40D: basens lengde i dager
VOLFAK40 = 3.0        # 40D: volum >= 3 x snitt 50 d
DYBDE40 = 0.20        # 40D: basedybde maks
OVER = 0.03           # begge: close maks 3 % over pivot
NAER40 = 0.05         # 40D: setup når kurs er maks 5 % under motstand
VCP_LOOK = 120        # VCP: lookback
SVING = 5             # VCP: svingpunkt +/- dager
STOY = 0.03           # VCP: ignorer kontraksjoner under 3 %
TOL = 1.15            # VCP: toleranse "stadig strammere"
MIN_K = 2             # VCP: min. antall kontraksjoner
MAKS_K = 6            # VCP: maks antall kontraksjoner
SISTE_MAKS = 0.10     # VCP: siste kontraksjon maks
UNDER_MAKS = 0.12     # VCP: kurs maks 12 % under pivot for "klar"
MIN_TT = 6            # begge: trend template >= 6/7
VOLFAK = 1.4          # VCP: volum >= 1,4 x snitt 50 d
MIN_OMS = 500_000     # begge: snittomsetning 20 d
MAKS_STOP = 0.07      # begge: stopp maks 7 % under kjøp
FERSK_D = 5           # status: brudd er ferskt i 5 dager
STATUS_D = 20         # status: vis brudd i 20 dager
LV_DAGER = 5          # brudd uten volum følges i 5 dager
VINDU_52U = 252
SMA200_STIGNING = 22
RS_PERIODER = (63, 126, 189, 252)
RS_VEKTER = (0.40, 0.20, 0.20, 0.20)
