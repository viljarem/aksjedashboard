// Kurs-connector: en liten MCP-server (Streamable HTTP, bare JSON-svar) for Cloudflare Workers.
// Henter kurser fra Yahoo Finance sitt chart-endepunkt. Ingen Claude-modell er involvert:
// Claude-siden kaller verktøyene direkte via claude.ai-connectoren.
//
// Adresse: https://<worker>.workers.dev/mcp/<NOKKEL>   (NOKKEL settes som hemmelig variabel)
//
// Verktøy:
//   siste_kurs { tickere: ["EQNR", "DNB", ...] }   siste kurs, endring og status per ticker
//   intradag   { ticker: "EQNR", intervall: "1m" | "5m" }   dagens søyler (tid, o, h, l, c, v)
//
// Kursene er Yahoos (for Oslo Børs vanligvis forsinket). De er et tillegg i appen;
// screener, lister og signaler bygger fortsatt på sluttkursene i kurs-data.

const VERSJON = "0.2.0";
const MAKS_TICKERE = 40; // Cloudflare gratis: høyst 50 utgående kall per forespørsel
const CACHE_SEK = 30; // samme kurs deles i 30 s mellom vinduer og enheter, så Yahoo får færre kall

const VERKTOY = [
  {
    name: "siste_kurs",
    description:
      "Siste kurs for én eller flere aksjer på Oslo Børs (Yahoo, forsinket). " +
      "Gir siste, forrige sluttkurs, endring i prosent, dagens høy/lav/volum, tidspunkt og status.",
    inputSchema: {
      type: "object",
      properties: {
        tickere: {
          type: "array",
          items: { type: "string" },
          minItems: 1,
          maxItems: MAKS_TICKERE,
          description: "Tickere som EQNR eller EQNR.OL. Uten punktum legges .OL til. Amerikanske: NVDA.US. Andre børser: Yahoos suffiks (f.eks. VOLV-B.ST).",
        },
      },
      required: ["tickere"],
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, openWorldHint: true },
  },
  {
    name: "intradag",
    description:
      "Dagens kursutvikling for én aksje på Oslo Børs (Yahoo, forsinket), som søyler med tid, open, høy, lav, close og volum.",
    inputSchema: {
      type: "object",
      properties: {
        ticker: { type: "string", description: "Ticker som EQNR eller EQNR.OL. Amerikanske: NVDA.US." },
        intervall: { type: "string", enum: ["1m", "2m", "5m", "15m", "1d"], default: "5m", description: "1d gir dagens søyle (open, høy, lav, siste, volum)." },
      },
      required: ["ticker"],
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, openWorldHint: true },
  },
];

function yahooSymbol(t) {
  const s = String(t || "").trim().toUpperCase();
  if (!/^[A-Z0-9][A-Z0-9.\-^=]{0,19}$/.test(s)) throw new Error(`Ugyldig ticker: ${t}`);
  if (s.endsWith(".US")) return s.slice(0, -3); // amerikanske aksjer: NVDA.US -> NVDA
  return s.includes(".") || s.startsWith("^") ? s : `${s}.OL`;
}

// Minne i workeren (lever så lenge Cloudflare holder den varm). Virker også på workers.dev,
// der Cloudflares cache ikke er slått på.
const MINNE = new Map();

async function hentChart(symbol, intervall) {
  const sti = `/v8/finance/chart/${encodeURIComponent(symbol)}?interval=${intervall}&range=1d&includePrePost=false`;
  return hentYahoo(sti, symbol, (j) => {
    const res = j?.chart?.result?.[0];
    if (!res) throw new Error(j?.chart?.error?.description || `Ingen data for ${symbol}`);
    return res;
  });
}

// Opptil 20 tickere i ett kall (Yahoos «spark»). Gir siste kurs, forrige close og handelsperioden.
async function hentSpark(symboler) {
  const sti = `/v8/finance/spark?symbols=${symboler.map(encodeURIComponent).join(",")}&range=1d&interval=5m`;
  return hentYahoo(sti, symboler.join(","), (j) => {
    if (!j || typeof j !== "object" || Array.isArray(j)) throw new Error("Uventet svar fra Yahoo");
    return j;
  });
}

async function hentYahoo(sti, hva, les) {
  const iMinne = MINNE.get(sti);
  if (iMinne && Date.now() - iMinne.t < CACHE_SEK * 1000) return iMinne.res;
  const cache = typeof caches !== "undefined" ? caches.default : null;
  const nokkel = new Request(`https://kurs-cache.local${sti}`);
  if (cache) {
    const treff = await cache.match(nokkel);
    if (treff) return treff.json();
  }
  let sisteFeil;
  for (const vert of ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]) {
    try {
      const r = await fetch(`https://${vert}${sti}`, {
        headers: { "User-Agent": "Mozilla/5.0 (kurs-connector)", Accept: "application/json" },
      });
      if (r.status === 404) throw new Error(`Fant ikke ${hva} hos Yahoo`);
      if (!r.ok) throw new Error(`Yahoo svarte ${r.status}`);
      const res = les(await r.json());
      MINNE.set(sti, { t: Date.now(), res });
      if (MINNE.size > 500) MINNE.delete(MINNE.keys().next().value);
      if (cache) {
        const lagre = new Response(JSON.stringify(res), { headers: { "Cache-Control": `max-age=${CACHE_SEK}` } });
        await cache.put(nokkel, lagre).catch(() => {});
      }
      return res;
    } catch (e) {
      sisteFeil = e;
      if (String(e.message).startsWith("Fant ikke") || String(e.message).includes("429")) break;
    }
  }
  throw sisteFeil;
}

const iso = (s) => (s ? new Date(s * 1000).toISOString() : null);
const rund = (x, d = 4) => (x == null || !isFinite(x) ? null : Math.round(x * 10 ** d) / 10 ** d);

// Status ut fra Yahoos handelsperiode. "stengt_endelig" betyr at sluttauksjonen er registrert
// (siste handel etter ordinær slutt), og at "siste" da er dagens sluttkurs hos Yahoo.
function status(meta, naa) {
  return statusFra(meta.currentTradingPeriod?.regular, meta.regularMarketTime, naa);
}
function statusFra(p, t, naa) {
  if (!p || !p.start || !p.end || !t) return "ukjent";
  if (naa < p.start) return t < p.start ? "for_apning" : "ukjent";
  if (naa < p.end) return "apen";
  if (t >= p.end) return "stengt_endelig";
  return naa > p.end + 30 * 60 ? "stengt" : "sluttauksjon";
}

function oppsummer(meta, naa) {
  const siste = meta.regularMarketPrice;
  const forrige = meta.chartPreviousClose ?? meta.previousClose;
  return {
    ticker: meta.symbol,
    navn: meta.shortName || meta.longName || null,
    valuta: meta.currency || null,
    siste: rund(siste),
    forrige_close: rund(forrige),
    endring_pst: forrige ? rund(((siste - forrige) / forrige) * 100, 2) : null,
    hoy: rund(meta.regularMarketDayHigh),
    lav: rund(meta.regularMarketDayLow),
    volum: meta.regularMarketVolume ?? null,
    tid: iso(meta.regularMarketTime),
    alder_sek: meta.regularMarketTime ? Math.max(0, Math.round(naa - meta.regularMarketTime)) : null,
    status: status(meta, naa),
    apner: iso(meta.currentTradingPeriod?.regular?.start),
    stenger: iso(meta.currentTradingPeriod?.regular?.end),
  };
}

async function sisteKurs(args) {
  const liste = Array.isArray(args?.tickere) ? args.tickere : [];
  if (!liste.length) throw new Error("tickere mangler");
  if (liste.length > MAKS_TICKERE) throw new Error(`Høyst ${MAKS_TICKERE} tickere per kall`);
  const naa = Date.now() / 1000;
  const inn = [...new Set(liste.map((t) => String(t).trim().toUpperCase()))];
  const sym = new Map(); // ticker -> Yahoo-symbol, eller feil
  for (const t of inn) {
    try { sym.set(t, yahooSymbol(t)); } catch (e) { sym.set(t, { feil: String(e.message || e) }); }
  }
  const gyldige = [...new Set([...sym.values()].filter((v) => typeof v === "string"))];
  const spark = {};
  for (let i = 0; i < gyldige.length; i += 20) {
    try { Object.assign(spark, await hentSpark(gyldige.slice(i, i + 20))); } catch (e) { /* reserve under */ }
  }
  const svar = await Promise.all(inn.map(async (t) => {
    const s = sym.get(t);
    if (typeof s !== "string") return { ticker: t, ...s };
    const sp = sparkOppsummer(spark[s], naa);
    if (sp) return sp;
    try {
      return oppsummer((await hentChart(s, "1d")).meta, naa); // reserve: ett kall for denne
    } catch (e) {
      return { ticker: s, feil: String(e.message || e) };
    }
  }));
  return { hentet: new Date(naa * 1000).toISOString(), kilde: "Yahoo Finance", kurser: svar };
}

function sparkOppsummer(x, naa) {
  if (!x || !Array.isArray(x.close) || !Array.isArray(x.timestamp)) return null;
  let i = x.close.length - 1;
  while (i >= 0 && x.close[i] == null) i--;
  if (i < 0) return null;
  const siste = x.close[i], t = x.timestamp[i], forrige = x.chartPreviousClose ?? x.previousClose;
  return {
    ticker: x.symbol,
    siste: rund(siste),
    forrige_close: rund(forrige),
    endring_pst: forrige ? rund(((siste - forrige) / forrige) * 100, 2) : null,
    tid: iso(t),
    alder_sek: Math.max(0, Math.round(naa - t)),
    status: statusFra({ start: x.start, end: x.end }, t, naa),
    apner: iso(x.start),
    stenger: iso(x.end),
  };
}

async function intradag(args) {
  const sym = yahooSymbol(args?.ticker);
  const intervall = ["1m", "2m", "5m", "15m", "1d"].includes(args?.intervall) ? args.intervall : "5m";
  const naa = Date.now() / 1000;
  const res = await hentChart(sym, intervall);
  const q = res.indicators?.quote?.[0] || {};
  const ts = res.timestamp || [];
  const soyler = [];
  for (let i = 0; i < ts.length; i++) {
    if (q.close?.[i] == null) continue;
    soyler.push([ts[i] * 1000, rund(q.open[i]), rund(q.high[i]), rund(q.low[i]), rund(q.close[i]), q.volume?.[i] ?? 0]);
  }
  return {
    hentet: new Date(naa * 1000).toISOString(),
    kilde: "Yahoo Finance",
    intervall,
    ...oppsummer(res.meta, naa),
    felt: ["tid_ms", "open", "hoy", "lav", "close", "volum"],
    soyler,
  };
}

async function kjorVerktoy(navn, args) {
  if (navn === "siste_kurs") return sisteKurs(args);
  if (navn === "intradag") return intradag(args);
  const e = new Error(`Ukjent verktøy: ${navn}`);
  e.rpc = -32602;
  throw e;
}

async function rpc(m) {
  const id = m?.id;
  const ok = (result) => ({ jsonrpc: "2.0", id, result });
  const feil = (code, message) => ({ jsonrpc: "2.0", id: id ?? null, error: { code, message } });
  if (!m || m.jsonrpc !== "2.0" || typeof m.method !== "string") return feil(-32600, "Ugyldig forespørsel");
  if (id === undefined) return null; // varsel (f.eks. notifications/initialized): ingen svar
  switch (m.method) {
    case "initialize":
      return ok({
        protocolVersion: m.params?.protocolVersion || "2025-06-18",
        capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "kurs-connector", title: "Kurser", version: VERSJON },
        instructions: "Forsinkede kurser fra Yahoo Finance for Oslo Børs. Bare lesing.",
      });
    case "ping":
      return ok({});
    case "tools/list":
      return ok({ tools: VERKTOY });
    case "tools/call":
      try {
        const data = await kjorVerktoy(m.params?.name, m.params?.arguments || {});
        return ok({ content: [{ type: "text", text: JSON.stringify(data) }], structuredContent: data });
      } catch (e) {
        if (e.rpc) return feil(e.rpc, e.message);
        return ok({ content: [{ type: "text", text: String(e.message || e) }], isError: true });
      }
    default:
      return feil(-32601, `Ukjent metode: ${m.method}`);
  }
}

const json = (body, status = 200, extra = {}) =>
  new Response(body == null ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...extra },
  });

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!env.NOKKEL || env.NOKKEL.length < 16) return json({ feil: "NOKKEL er ikke satt (minst 16 tegn)" }, 500);
    if (url.pathname !== `/mcp/${env.NOKKEL}`) return new Response("Not found", { status: 404 });
    if (request.method === "GET") return new Response("Method not allowed", { status: 405, headers: { Allow: "POST" } });
    if (request.method === "DELETE") return new Response(null, { status: 204 });
    if (request.method !== "POST") return new Response("Method not allowed", { status: 405, headers: { Allow: "POST" } });

    let body;
    try {
      body = await request.json();
    } catch {
      return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Ugyldig JSON" } }, 400);
    }
    const sid = { "Mcp-Session-Id": request.headers.get("Mcp-Session-Id") || crypto.randomUUID() };
    if (Array.isArray(body)) {
      const svar = (await Promise.all(body.map(rpc))).filter(Boolean);
      return svar.length ? json(svar, 200, sid) : new Response(null, { status: 202, headers: sid });
    }
    const svar = await rpc(body);
    return svar ? json(svar, 200, sid) : new Response(null, { status: 202, headers: sid });
  },
};
