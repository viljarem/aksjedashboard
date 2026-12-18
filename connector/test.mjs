// Lokal test av worker.js: kjører fetch-handleren som Cloudflare ville gjort, mot ekte Yahoo.
// Kjør: NODE_USE_ENV_PROXY=1 node test.mjs   (proxy-variabelen trengs bare bak en proxy)
let yahoo = 0;
const ekte = globalThis.fetch;
globalThis.fetch = (u, o) => { yahoo++; return ekte(u, o); };
const w = (await import("./worker.js")).default;
const env = { NOKKEL: "testnokkel-1234567890" };
const url = `https://x.workers.dev/mcp/${env.NOKKEL}`;
const post = async (body) => {
  const r = await w.fetch(new Request(url, { method: "POST", body: JSON.stringify(body), headers: { "content-type": "application/json" } }), env);
  return [r.status, r.status === 202 ? null : await r.json()];
};
const sjekk = (navn, ok) => { console.log((ok ? "OK   " : "FEIL ") + navn); if (!ok) process.exitCode = 1; };

let [s, j] = await post({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } } });
sjekk("initialize", s === 200 && j.result.serverInfo.name === "kurs-connector");
[s] = await post({ jsonrpc: "2.0", method: "notifications/initialized" });
sjekk("varsel gir 202", s === 202);
[s, j] = await post({ jsonrpc: "2.0", id: 2, method: "tools/list" });
sjekk("tools/list", j.result.tools.map((t) => t.name).join() === "siste_kurs,intradag");
[s, j] = await post({ jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "siste_kurs", arguments: { tickere: ["EQNR", "DNB.OL", "FINNESIKKE123"] } } });
const k = j.result.structuredContent.kurser;
console.log(JSON.stringify(k, null, 1));
sjekk("siste_kurs EQNR har kurs", k[0].siste > 0 && k[0].ticker === "EQNR.OL");
sjekk("ukjent ticker gir feil per ticker", !!k[2].feil);
[s, j] = await post({ jsonrpc: "2.0", id: 4, method: "tools/call", params: { name: "intradag", arguments: { ticker: "EQNR", intervall: "1m" } } });
const d = j.result.structuredContent;
console.log("intradag", d.ticker, d.soyler.length, "søyler", JSON.stringify(d.soyler[0]), JSON.stringify(d.soyler.at(-1)), d.status, d.siste, d.tid);
sjekk("intradag har søyler", d.soyler.length > 50);
sjekk("siste søyle close nær siste kurs", Math.abs(d.soyler.at(-1)[4] - d.siste) / d.siste < 0.02);
sjekk("størrelse intradag (byte)", JSON.stringify(j).length < 200000);
console.log("svarstørrelse intradag:", JSON.stringify(j).length, "byte");
const feil = await w.fetch(new Request("https://x.workers.dev/mcp/feil", { method: "POST", body: "{}" }), env);
sjekk("feil nøkkel gir 404", feil.status === 404);
[s, j] = await post({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "siste_kurs", arguments: { tickere: ["EQ NR"] } } });
sjekk("ugyldig ticker håndteres", j.result.structuredContent.kurser[0].feil.startsWith("Ugyldig"));
[s, j] = await post({ jsonrpc: "2.0", id: 6, method: "tools/call", params: { name: "siste_kurs", arguments: { tickere: ["NVDA.US"] } } });
sjekk("NVDA.US gir NVDA", j.result.structuredContent.kurser[0].ticker === "NVDA" && j.result.structuredContent.kurser[0].siste > 0);
const TI = ["EQNR", "DNB", "KOG", "AKRBP", "FRO", "VAR", "NHY", "MOWI", "TEL", "YAR", "ORK", "NOD", "SALM", "SUBC", "HUNT", "STB", "AKER", "VEND", "TOM", "GJF", "KIT", "AUTO", "OET", "BWLPG", "AHTS", "SB1NO", "NAS", "DOFG", "HAFNI", "HAUTO", "BAKKA", "JACK", "KMAR", "CMBTO", "TGS", "SCATC", "PROT", "CAPT", "KCC", "FINNESIKKE123"]; // de 39 mest omsatte + én ukjent
yahoo = 0;
[s, j] = await post({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name: "siste_kurs", arguments: { tickere: TI } } });
const kk = j.result.structuredContent.kurser;
console.log("40 tickere:", kk.filter((k) => k.siste > 0).length, "med kurs,", kk.filter((k) => k.feil).length, "feil, Yahoo-kall:", yahoo, "| status EQNR:", kk[0].status, kk[0].tid, "| feil:", JSON.stringify(kk.find((k) => k.feil)));
sjekk("40 tickere gir kurs (unntatt ukjent)", kk.filter((k) => k.siste > 0).length === 39);
sjekk("alle med kurs har dagsvolum, høy og lav", kk.filter((k) => k.siste > 0).every((k) => k.volum != null && k.hoy >= k.lav));
sjekk("høyst 4 Yahoo-kall for 40 tickere (2 samlekall + reserve for ukjente)", yahoo <= 4);
[s, j] = await post({ jsonrpc: "2.0", id: 8, method: "tools/call", params: { name: "intradag", arguments: { ticker: "EQNR", intervall: "1d" } } });
const ds = j.result.structuredContent;
console.log("dagens søyle:", JSON.stringify(ds.soyler), ds.status, ds.volum);
sjekk("1d gir én søyle med OHLC", ds.soyler.length === 1 && ds.soyler[0][2] >= ds.soyler[0][3]);
