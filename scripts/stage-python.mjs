import { modules } from "../public/incident-modules.mjs";
import { copyFileSync, mkdirSync } from "node:fs";

// Ship only the local runtime and the pure incident module, never server code.
const target = "public/local-python";
mkdirSync(target, { recursive: true });
for (const file of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
  copyFileSync("node_modules/pyodide/" + file, target + "/" + file);
}
for (const name of modules) {
  copyFileSync("backend/incidents/" + name + ".py", target + "/" + name + ".py");
}
