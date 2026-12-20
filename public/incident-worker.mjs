import { loadPyodide } from "./local-python/pyodide.mjs";

self.onmessage = async ({ data }) => {
  try {
    const base = new URL("./local-python/", self.location.href).href;
    const [runtime, source] = await Promise.all([
      loadPyodide({ indexURL: base }),
      fetch(base + "engine.py").then(response => {
        if (!response.ok) throw Error();
        return response.text();
      }),
    ]);
    runtime.runPython(source);
    // Values are passed as arguments, never interpolated into executable code.
    const result = runtime.globals.get("preview")(data.logs, data.baseline, data.notes);
    self.postMessage(result.toJs({ dict_converter: Object.fromEntries }));
  } catch {
    self.postMessage(null);
  }
};
