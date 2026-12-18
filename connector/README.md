# Kurs-connector (test)

En liten MCP-server som henter forsinkede kurser fra Yahoo Finance. Claude-siden kaller den
direkte via en claude.ai-connector, så det brukes ingen Claude-tokens per oppdatering.

Dette er et tillegg og et forsøk. Appen (`app/`), kveldsoppdateringen og kurs-data er ikke endret.
Sluttkursene appen bygger på kommer fortsatt fra kurs-data, som selv henter fra Yahoo, så
sluttkurs og dagsvolum herfra er de samme som der etter sluttauksjonen.

- `worker.js` – serveren (Cloudflare Workers, ingen avhengigheter).
- `test.mjs` – lokal test mot ekte Yahoo: `node test.mjs` (bak proxy: `NODE_USE_ENV_PROXY=1 node test.mjs`).
- `../poc/kurstest.html` – testsiden, publisert som egen Claude-side.

Verktøy: `siste_kurs { tickere: [...] }` (opptil 40, hentes 20 om gangen) og `intradag { ticker, intervall }` (`1d` gir dagens søyle). Tickere uten
punktum får `.OL`; amerikanske aksjer skrives `NVDA.US`. Status `stengt_endelig` betyr at sluttauksjonen er registrert og at `siste`
er dagens sluttkurs. Fra versjon 0.3.0 gir `siste_kurs` også dagens `volum`, `hoy`, `lav` og `navn` (Yahoos v7-spark),
som appen bruker til relativt volum mot snittet siste 50 dager.

Merk: volumet i Yahoos minuttsøyler stemmer ikke med dagsvolumet. Bruk feltet `volum`
(dagsvolum) og ikke summen av søylene.

## Oppsett (én gang)

1. Lag en lang tilfeldig nøkkel, minst 16 tegn, bare bokstaver og tall, for eksempel med
   `openssl rand -hex 24` eller en passordgenerator. Nøkkelen er en del av adressen, så ingen
   andre kan bruke serveren uten den.
2. Cloudflare (gratis konto): Workers & Pages → Create → Worker → start fra «Hello World»,
   kall den `kurser` → Deploy → Edit code → lim inn hele `worker.js` → Deploy.
3. Workerens Settings → Variables and Secrets → legg til en **Secret** med navnet `NOKKEL`
   og nøkkelen fra punkt 1 → Deploy.
4. Adressen blir `https://kurser.<ditt-subdomene>.workers.dev/mcp/<NOKKEL>`.
5. claude.ai → Innstillinger → Connectors → Legg til egen connector. Navn: **Kurser**
   (nøyaktig slik, siden ser etter dette navnet). URL: adressen fra punkt 4. Ingen innlogging.
6. Åpne testsiden og godkjenn at den får bruke «Kurser».

## Rulle tilbake

Slett connectoren i claude.ai og workeren i Cloudflare. Ingenting annet er avhengig av dem.
