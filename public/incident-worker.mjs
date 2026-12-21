import { modules } from "./incident-modules.mjs";
import { loadPyodide } from "./local-python/pyodide.mjs";

async function initialize() {
    const base = new URL("./local-python/", self.location.href).href;
    const runtime = await loadPyodide({ indexURL: base });
    runtime.FS.mkdirTree("/home/pyodide/incidents");
    await Promise.all(modules.map(async name => {
      const response = await fetch(base + name + ".py");
      if (!response.ok) throw Error();
      runtime.FS.writeFile("/home/pyodide/incidents/" + name + ".py", await response.text());
    }));
    return runtime.runPython("from incidents.interface import session\nsession()");
}

let dispatch;
self.onmessage = async ({ data }) => {
  try {
    dispatch ??= initialize();
    const invoke = await dispatch;
    self.postMessage({ value: JSON.parse(invoke(JSON.stringify(data))), sequence:data.sequence });
  } catch {
    self.postMessage(null);
  }
};
