import { copyFileSync, mkdirSync } from "node:fs";

// Ship only the local runtime and the pure incident module, never server code.
const target = "public/local-python";
mkdirSync(target, { recursive: true });
for (const file of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  copyFileSync("node_modules/pyodide/" + file, target + "/" + file);
}
copyFileSync("backend/incidents/engine.py", target + "/engine.py");
copyFileSync("backend/incidents/reports.py", target + "/reports.py");
copyFileSync("backend/incidents/browser.py", target + "/browser.py");
copyFileSync("backend/incidents/ai.py", target + "/ai.py");
copyFileSync("backend/incidents/analyst.py", target + "/analyst.py");
for (const name of ["prompts", "repairs", "privacy", "workspace", "interface", "desk", "editor", "inspection", "grounding"]) {
  copyFileSync("backend/incidents/" + name + ".py", target + "/" + name + ".py");
}
