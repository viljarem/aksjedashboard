# aksjedashboard

App for Oslo Børs: dashbord, screener (Minervini trend template) og chart med
kjøpssignaler etter regelsett K2 (40D-base og VCP).

- `motor/` – signalmotoren. Port av Pine-scriptet `breakout_40d_vcp.pine` v1.1.2 fra
  kurs-data, bar for bar: kjøp, exit, brudd uten nok volum, setups og status.
- `bygg/eksporter.py` – kjører motoren på kursene i kurs-data og skriver `app/screener.json`
  og `app/d/00.json … 23.json`.
- `app/index.html` – selve appen (Highcharts Stock).
- Dagbok: notater, valgfritt festet til en ticker, lagres privat per bruker i Claude-sidens
  database (`data/users/<id>/dagbok/notater`, ett dokument per notat) med kopi i nettleseren.
- Handelslogg: brukerens egne kjøp og salg (ikke modellhandlene), med setup, kriterier, kurtasje,
  resultat i kroner, prosent og R, og evaluering. Samme lagring: `data/users/<id>/logg/handler`.
- Ideer: chartet lagret som idé (dato, utsnitt, tegninger, tekst, bilde) i `data/users/<id>/ideer/liste`.
  Avspilling kutter kursfilen ved idédatoen (`kuttFil`) og legger på én dag om gangen.
- Appen vises som en Claude-side. En planlagt Claude-oppgave kjører `bygg.eksporter` etter
  børsslutt og publiserer `app/` dit. Ingenting kjøres på GitHub i dette repoet.

## Tester

```
pip install -r requirements.txt pytest
python -m pytest
```

`tests/test_motor_mot_pine.py` sjekker at motoren gir de samme signalene som Pine-scriptet:
`tests/pine_referanse.py` er Pine-scriptet v1.1.2 oversatt linje for linje, og begge kjøres
på syntetiske kurser med brudd, brudd uten volum, setups, stopp og exit. Endres Pine-scriptet,
må referansen oppdateres på samme måte. `tests/test_eksporter.py` kjører eksporten på en
liten falsk kurs-data-mappe, også uten OSEBX.

Kursene hentes ikke her. De kommer fra `viljarem/kurs-data`, som allerede har daglig
jobb med backup-kjøringer og kvalitetskontroll.

```
pip install -r requirements.txt
git clone https://github.com/viljarem/kurs-data
python -m bygg.eksporter kurs-data app
python -m http.server -d app 8000
```
