import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { loadPyodide } from "pyodide";
import { redactLogs } from "../app/redaction.ts";

const python = await loadPyodide();
python.runPython(readFileSync("public/local-python/engine.py", "utf8"));
const preview = python.globals.get("preview");
for (const logs of [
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
