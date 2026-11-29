// Stage 2: hourly aggregates (avg,min,max,count) per time series -> gzipped CSV. Resumable (skips finished files).
const OUT = "/Users/arvind/Developer/cognite-oid/data";
const fs = await import("node:fs/promises");
const zlib = await import("node:zlib");
const task = await taskSpace(1);
const page = task.page("p1");
const BASE = "https://api.cognitedata.com/api/v1/projects/";
const H = 3600_000, CONC = 8;

let tok, tokAt = 0;
async function token() {
  if (Date.now() - tokAt > 60_000) {
    tok = await page.evaluate(() => {
      const k = Object.keys(localStorage).find((k) => k.startsWith("@cognite/auth-client/tokens"));
      return JSON.parse(localStorage.getItem(k)).accessToken;
    });
    tokAt = Date.now();
  }
  return tok;
}
async function api(p, route, body) {
  for (let i = 0; i < 8; i++) {
    const res = await fetch(BASE + p + route, { method: "POST", headers: { Authorization: "Bearer " + (await token()), "content-type": "application/json" }, body: JSON.stringify(body) });
    if (res.status === 401) { tokAt = 0; continue; }
    if (res.status === 429 || res.status >= 500) { await new Promise((r) => setTimeout(r, 1500 * (i + 1))); continue; }
    const j = await res.json();
    if (!res.ok) throw new Error(`${res.status} ${j?.error?.message}`);
    return j;
  }
  throw new Error("retries exhausted");
}

const jobs = [];
for (const p of ["publicdata", "publicdatacdm"]) {
  await fs.mkdir(`${OUT}/${p}/hourly`, { recursive: true });
  const ts = (await fs.readFile(`${OUT}/${p}/timeseries.jsonl`, "utf8")).trim().split("\n").map(JSON.parse);
  for (const t of ts) jobs.push({ p, t });
}
let done = 0, rows = 0, skipped = 0, failed = 0;
const started = Date.now();

async function run({ p, t }) {
  const file = `${OUT}/${p}/hourly/${t.id}.csv.gz`;
  try { await fs.access(file); done++; return; } catch {}
  if (t.isString) { skipped++; done++; return; }
  try {
    const first = (await api(p, "/timeseries/data/list", { items: [{ id: t.id }], start: 0, limit: 1 })).items[0].datapoints[0];
    if (!first) { skipped++; done++; return; }
    const last = (await api(p, "/timeseries/data/latest", { items: [{ id: t.id, before: "now" }] })).items[0].datapoints[0];
    const end = last.timestamp + H;
    const lines = ["timestamp,average,min,max,count"];
    let start = Math.floor(first.timestamp / H) * H;
    while (start < end) {
      const dps = (await api(p, "/timeseries/data/list", { items: [{ id: t.id }], start, end, granularity: "1h", aggregates: ["average", "min", "max", "count"], limit: 10000 })).items[0].datapoints;
      if (!dps.length) break;
      for (const d of dps) lines.push(`${new Date(d.timestamp).toISOString()},${d.average},${d.min},${d.max},${d.count}`);
      rows += dps.length;
      if (dps.length < 10000) break;
      start = dps[dps.length - 1].timestamp + H;
    }
    const tmp = file + ".part";
    await fs.writeFile(tmp, zlib.gzipSync(lines.join("\n") + "\n"));
    await fs.rename(tmp, file);
  } catch (e) { failed++; console.log("FAIL", p, t.id, t.externalId, e.message); }
  done++;
}

let i = 0;
const progress = setInterval(() => console.log(`[${((Date.now() - started) / 60000).toFixed(1)}m] ${done}/${jobs.length} series, ${rows} rows, skipped ${skipped}, failed ${failed}`), 30_000);
await Promise.all(Array.from({ length: CONC }, async () => { while (i < jobs.length) await run(jobs[i++]); }));
clearInterval(progress);
console.log(`DONE ${done}/${jobs.length} series, ${rows} rows, skipped ${skipped}, failed ${failed}, ${((Date.now() - started) / 60000).toFixed(1)} min`);
