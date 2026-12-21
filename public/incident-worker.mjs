import { loadPyodide } from "./local-python/pyodide.mjs";

self.onmessage = async ({ data }) => {
  try {
    const base = new URL("./local-python/", self.location.href).href;
    const runtime = await loadPyodide({ indexURL: base });
    runtime.FS.mkdirTree("/home/pyodide/incidents");
    await Promise.all(["engine", "privacy", "analyst", "reports", "ai", "prompts", "repairs", "desk", "editor", "inspection", "grounding", "browser"].map(async name => {
      const response = await fetch(base + name + ".py");
      if (!response.ok) throw Error();
      runtime.FS.writeFile("/home/pyodide/incidents/" + name + ".py", await response.text());
    }));
    runtime.runPython("from incidents.browser import invoke");
    const result = runtime.globals.get("invoke")(JSON.stringify(data));
    self.postMessage({ value: JSON.parse(result) });
  } catch {
    self.postMessage(null);
  }
};
