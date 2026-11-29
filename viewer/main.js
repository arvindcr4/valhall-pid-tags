import { Cognite3DViewer, CogniteCadModel } from "@cognite/reveal";
import { CogniteClient } from "@cognite/sdk";

const info = document.getElementById("info");
const select = document.getElementById("model");

// Reveal requires a client object, but _localModels ignores it and never calls Cognite.
const sdk = new CogniteClient({ appId: "local-viewer", project: "local", oidcTokenProvider: async () => "" });
const viewer = new Cognite3DViewer({ sdk, domElement: document.getElementById("viewer"), _localModels: true });

let model;
async function load(path) {
  if (model) viewer.removeModel(model);
  info.textContent = `Loading ${path}…`;
  try {
    model = await viewer.addCadModel({ modelId: -1, revisionId: -1, localPath: path });
    viewer.fitCameraToModel(model, 0);
    info.textContent = `${select.selectedOptions[0].text} loaded. Click an object to see its tree index.`;
  } catch (e) {
    info.textContent = `Failed: ${e.message ?? e}`;
    console.error(e);
  }
}

viewer.on("click", async (ev) => {
  const hit = await viewer.getIntersectionFromPixel(ev.offsetX, ev.offsetY);
  if (!hit || !(hit.model instanceof CogniteCadModel)) return;
  const p = hit.point;
  info.textContent = `treeIndex ${hit.treeIndex}  @ (${p.x.toFixed(1)}, ${p.y.toFixed(1)}, ${p.z.toFixed(1)})`;
});

select.addEventListener("change", () => load(select.value));
document.getElementById("fit").addEventListener("click", () => model && viewer.fitCameraToModel(model, 500));
load(select.value);
