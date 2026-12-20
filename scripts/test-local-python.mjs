import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { loadPyodide } from "pyodide";
import { redactLogs } from "../app/redaction.ts";

// A long non-address must not cause a retry at every character.
const excerpt = "a".repeat(100_000);
const started = performance.now();
assert.equal(redactLogs(excerpt), excerpt);
assert.ok(performance.now() - started < 2000, "Slow masking of a single long word");

const python = await loadPyodide();
python.FS.mkdirTree("/home/pyodide/incidents");
for (const file of ["privacy", "engine"]) {
  python.FS.writeFile("/home/pyodide/incidents/" + file + ".py", readFileSync("public/local-python/" + file + ".py"));
}
python.runPython("from incidents.engine import preview");
const preview = python.globals.get("preview");
for (const logs of [
  excerpt + " dev@example.org",
  "Host: api.internal.example\nAuthorization: Bearer abc",
  "user=dev@example.org\nX-API-Key: abc\n192.0.2.1\n2001:db8::1",
  "🔍\r\nGET /path 500\rretry",
  'token=[MANUALLY_REDACTED]\n{"refresh_token":"secret"}',
]) {
  const result = preview(logs, "ok", " user=dev@example.org ");
  const { text, logsStart, logsEnd, baselineRange, notesStart } = result.toJs({ dict_converter: Object.fromEntries });
  assert.equal(text.slice(logsStart, logsEnd), redactLogs(logs).replace(/\r\n?/g, "\n"));
  assert.equal(text.slice(baselineRange.start, baselineRange.end), "ok");
  assert.equal(text.slice(notesStart), "user=[REDACTED_EMAIL]");
  result.destroy();
}
preview.destroy();
