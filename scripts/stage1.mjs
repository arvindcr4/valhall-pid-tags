// Stage 1: metadata catalogs, files, P&ID annotations. Run via: ego-browser nodejs < stage1.mjs
const OUT = "/Users/arvind/Developer/cognite-oid/data";
const fs = await import("node:fs/promises");
const path = await import("node:path");
const task = await taskSpace(1);
const page = task.page("p1");
const BASE = "https://api.cognitedata.com/api/v1/projects/";

const token = () => page.evaluate(() => {
  const k = Object.keys(localStorage).find((k) => k.startsWith("@cognite/auth-client/tokens"));
  return JSON.parse(localStorage.getItem(k)).accessToken;
});
async function api(p, route, body, tries = 5) {
  for (let i = 0; i < tries; i++) {
    const res = await fetch(BASE + p + route, {
      method: body ? "POST" : "GET",
      headers: { Authorization: "Bearer " + (await token()), "content-type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (res.status === 429 || res.status >= 500) { await new Promise((r) => setTimeout(r, 2000 * (i + 1))); continue; }
    const j = await res.json();
    if (!res.ok) throw new Error(`${p}${route} ${res.status} ${j?.error?.message}`);
    return j;
  }
  throw new Error(`${p}${route} retries exhausted`);
}
async function listAll(p, route, body = {}) {
  const items = []; let cursor;
  do {
    const j = await api(p, route, { ...body, limit: 1000, ...(cursor ? { cursor } : {}) });
    items.push(...j.items); cursor = j.nextCursor;
  } while (cursor);
  return items;
}
const writeJsonl = async (file, items) => {
  await fs.mkdir(path.dirname(file), { recursive: true });
  await fs.writeFile(file, items.map((x) => JSON.stringify(x)).join("\n") + "\n");
  return items.length;
};
const summary = {};

for (const p of ["publicdata", "publicdatacdm"]) {
  const s = (summary[p] = {});
  for (const r of ["assets", "timeseries", "files"]) {
    try { s[r] = await writeJsonl(`${OUT}/${p}/${r}.jsonl`, await listAll(p, `/${r}/list`)); }
    catch (e) { s[r] = "ERR " + e.message; }
  }
  // files + annotations
  const files = (await fs.readFile(`${OUT}/${p}/files.jsonl`, "utf8")).trim().split("\n").filter(Boolean).map(JSON.parse);
  let downloaded = 0, bytes = 0; const anns = [];
  for (const f of files) {
    try {
      const { items } = await api(p, "/files/downloadlink", { items: [{ id: f.id }] });
      const res = await fetch(items[0].downloadUrl);
      const buf = Buffer.from(await res.arrayBuffer());
      const name = `${f.id}_${(f.name || "file").replace(/[^\w.\-]+/g, "_")}`;
      await fs.mkdir(`${OUT}/${p}/files`, { recursive: true });
      await fs.writeFile(`${OUT}/${p}/files/${name}`, buf);
      downloaded++; bytes += buf.length;
    } catch (e) { console.log("file fail", p, f.id, f.name, e.message); }
    try { anns.push(...(await listAll(p, "/annotations/list", { filter: { annotatedResourceType: "file", annotatedResourceIds: [{ id: f.id }] } }))); }
    catch (e) { /* no access */ }
  }
  s.filesDownloaded = `${downloaded}/${files.length} (${(bytes / 1e6).toFixed(1)} MB)`;
  s.annotations = await writeJsonl(`${OUT}/${p}/annotations.jsonl`, anns);
}

// CDM instances (publicdatacdm only has DM read)
const p = "publicdatacdm";
const views = [["CogniteAsset", "node"], ["CogniteTimeSeries", "node"], ["CogniteFile", "node"], ["CogniteDiagramAnnotation", "edge"]];
for (const [v, instanceType] of views) {
  const src = { type: "view", space: "cdf_cdm", externalId: v, version: "v1" };
  try {
    const items = []; let cursor;
    do {
      const j = await api(p, "/models/instances/list", { instanceType, sources: [{ source: src }], filter: { hasData: [src] }, limit: 1000, ...(cursor ? { cursor } : {}) });
      items.push(...j.items); cursor = j.nextCursor;
    } while (cursor);
    summary[p]["cdm_" + v] = await writeJsonl(`${OUT}/${p}/cdm/${v}.jsonl`, items);
  } catch (e) { summary[p]["cdm_" + v] = "ERR " + e.message; }
}
await fs.writeFile(`${OUT}/stage1-summary.json`, JSON.stringify(summary, null, 1));
console.log(JSON.stringify(summary, null, 1));
