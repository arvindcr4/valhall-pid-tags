// Stage 3: download 3D outputs (preview GLB, node metadata, glTF sector directories) from the viewer's endpoints.
const OUT = "/Users/arvind/Developer/cognite-oid/data/3d";
const fs = await import("node:fs/promises");
const task = await taskSpace(1);
const page = task.page("p1");
const API = "https://api.cognitedata.com/api/v1/projects/";
let tok, tokAt = 0;
const token = async () => {
  if (Date.now() - tokAt > 60_000) {
    tok = await page.evaluate(() => JSON.parse(localStorage.getItem(Object.keys(localStorage).find((k) => k.startsWith("@cognite/auth-client/tokens")))).accessToken);
    tokAt = Date.now();
  }
  return tok;
};
async function blob(p, path) {
  for (let i = 0; i < 6; i++) {
    const r = await fetch(`${API}${p}/3d/files/${path}`, { headers: { Authorization: "Bearer " + (await token()) } });
    if (r.status === 401) { tokAt = 0; continue; }
    if (r.status === 429 || r.status >= 500) { await new Promise((s) => setTimeout(s, 1500 * (i + 1))); continue; }
    if (!r.ok) throw new Error(`${path} ${r.status} ${(await r.text()).slice(0, 150)}`);
    return Buffer.from(await r.arrayBuffer());
  }
  throw new Error(`${path} retries exhausted`);
}
const MODELS = [
  ["publicdata", "Valhall_PH", { "preview-glb": 8618272035301929, "nodes-json": 1971908375276914, "gltf-directory": 8330448988259185 }],
  ["publicdata", "Valhall_PH_colored", { "node-property-metadata-json": 151850479425164, "gltf-directory": 8310293239215528 }],
  ["publicdatacdm", "Valhall_cdm_8505728997434361", { "node-property-metadata-json": 7342587336144665, "gltf-directory": 7783518825910609 }],
  ["publicdatacdm", "Valhall_cdm_8401684944741300", { "node-property-metadata-json": 2720702639980887, "gltf-directory": 2997370586762896 }],
  ["publicdatacdm", "Valhall_cdm_3361690366180004", { "node-property-metadata-json": 3549654821156229, "gltf-directory": 7662551992688230 }],
];
const summary = {};
for (const [p, name, outs] of MODELS) {
  const dir = `${OUT}/${name}`; await fs.mkdir(dir, { recursive: true });
  const s = (summary[name] = {});
  for (const [fmt, id] of Object.entries(outs)) {
    try {
      if (fmt !== "gltf-directory") {
        const b = await blob(p, `${id}`);
        const ext = fmt === "preview-glb" ? "glb" : "json";
        await fs.writeFile(`${dir}/${fmt}.${ext}`, b);
        s[fmt] = `${(b.length / 1e6).toFixed(1)} MB`;
        continue;
      }
      const sceneBuf = await blob(p, `${id}/scene.json`);
      await fs.mkdir(`${dir}/gltf`, { recursive: true });
      await fs.writeFile(`${dir}/gltf/scene.json`, sceneBuf);
      const scene = JSON.parse(sceneBuf);
      const files = new Set();
      for (const sec of scene.sectors || []) if (sec.sectorFileName) files.add(sec.sectorFileName);
      let bytes = 0, n = 0, fail = 0; const list = [...files];
      let i = 0;
      await Promise.all(Array.from({ length: 8 }, async () => {
        while (i < list.length) {
          const f = list[i++];
          try { await fs.access(`${dir}/gltf/${f}`); n++; continue; } catch {}
          try { const b = await blob(p, `${id}/${f}`); await fs.writeFile(`${dir}/gltf/${f}`, b); bytes += b.length; n++; }
          catch (e) { fail++; if (fail < 4) console.log("sector fail", name, f, e.message); }
        }
      }));
      s[fmt] = `${n}/${list.length} sectors, ${(bytes / 1e6).toFixed(1)} MB new, ${fail} failed`;
    } catch (e) { s[fmt] = "ERR " + e.message; }
    console.log(name, fmt, s[fmt]);
  }
}
await fs.writeFile(`${OUT}/summary.json`, JSON.stringify(summary, null, 1));
console.log(JSON.stringify(summary, null, 1));
