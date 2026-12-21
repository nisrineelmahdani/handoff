import { loadPyodide } from "./local-python/pyodide.mjs";

async function initialize(session) {
    const base = new URL("./local-python/", self.location.href).href;
    const runtime = await loadPyodide({ indexURL: base });
    runtime.FS.mkdirTree("/home/pyodide/incidents");
    await Promise.all(["engine", "privacy", "analyst", "reports", "ai", "prompts", "repairs", "workspace", "interface", "desk", "editor", "inspection", "grounding", "browser"].map(async name => {
      const response = await fetch(base + name + ".py");
      if (!response.ok) throw Error();
      runtime.FS.writeFile("/home/pyodide/incidents/" + name + ".py", await response.text());
    }));
    return runtime.runPython(session
      ? "from incidents.interface import session\nsession()"
      : "from incidents.browser import invoke\ninvoke");
}

let dispatch;
self.onmessage = async ({ data }) => {
  try {
    dispatch ??= initialize(data.session === true);
    const invoke = await dispatch;
    self.postMessage({ value: JSON.parse(invoke(JSON.stringify(data))), sequence:data.sequence });
  } catch {
    self.postMessage(null);
  }
};
