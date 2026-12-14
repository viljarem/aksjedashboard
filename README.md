# aksjedashboard

App for Oslo Børs: dashbord, screener (Minervini trend template) og chart med
kjøpssignaler etter regelsett K2 (40D-base og VCP).

- `motor/` – signalmotoren. Port av Pine-scriptet `breakout_40d_vcp.pine` v1.1.2 fra
  kurs-data, bar for bar: kjøp, exit, brudd uten nok volum, setups og status.
- `bygg/eksporter.py` – kjører motoren på kursene i kurs-data og skriver `app/screener.json`
  og `app/d/00.json … 23.json`.
- `app/index.html` – selve appen (Highcharts Stock).
- Appen vises som en Claude-side. En planlagt Claude-oppgave kjører `bygg.eksporter` etter
  børsslutt og publiserer `app/` dit. Ingenting kjøres på GitHub i dette repoet.

Kursene hentes ikke her. De kommer fra `viljarem/kurs-data`, som allerede har daglig
jobb med backup-kjøringer og kvalitetskontroll.

```
pip install -r requirements.txt
git clone https://github.com/viljarem/kurs-data
python -m bygg.eksporter kurs-data app
python -m http.server -d app 8000
```
