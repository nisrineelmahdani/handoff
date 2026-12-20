import { spawnSync } from "node:child_process";
import { realpathSync, mkdtempSync, writeFileSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { webhookTest } from "./webhook-contract.mjs";

export const hash = bytes => createHash("sha256").update(bytes).digest("hex");
const reporter = fileURLToPath(new URL("./report.mjs", import.meta.url));

function execute(source, test, timeout) {
  const cwd = mkdtempSync(join(realpathSync(tmpdir()), "webhook-"));
  try {
    writeFileSync(join(cwd, "webhook.mjs"), source);
    const path = join(cwd, "webhook.test.mjs");
    writeFileSync(path, test);
    if (hash(readFileSync(path)) !== hash(webhookTest.content)) return;
    const result = spawnSync(process.execPath, [
      "--permission", "--allow-fs-read=" + cwd, "--allow-fs-read=" + reporter,
      "--test", "--test-isolation=none", "--test-reporter=" + reporter, "webhook.test.mjs",
    ], { cwd, env: {}, timeout, killSignal: "SIGKILL", encoding: "utf8", maxBuffer: 65536 });
    if (result.error || result.signal || result.stderr || ![0, 1].includes(result.status)) return;
    const events = result.stdout.trim().split("\n").map(line => JSON.parse(line));
    const cases = events.filter(e => e.name);
    const [duplicate, distinct, first] = cases;
    const records = events.find(e => Number.isSafeInteger(e.records))?.records;
    if (events.length !== 4 || cases.length !== 3 || records === undefined ||
        duplicate.name !== "duplicate delivery" || distinct.name !== "distinct events" ||
        first.name !== "first delivery" || cases.some(e => e.skipped || (!e.pass && !e.assertion)) ||
        (result.status === 0) !== cases.every(e => e.pass)) return;
    const controls = distinct.pass && first.pass;
    const reproduced = controls && !duplicate.pass && duplicate.label === "duplicate-record-count" &&
      duplicate.operator === "strictEqual" && duplicate.actual === records && records === 2 && duplicate.expected === 1;
    return { records, controls, reproduced, pass: result.status === 0 && records === 1 };
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
}

export function compare(original, candidate, test, timeout = 5000) {
  if (hash(test) !== hash(webhookTest.content)) return { status: "inconclusive" };
  try {
    const before = execute(original, test, timeout);
    const after = execute(candidate, test, timeout);
    const status = !before || !after ? "inconclusive" :
      before.pass ? "not_reproduced" : !before.reproduced ? "inconclusive" :
      after.pass ? "verified" : "failed";
    return { status, before, after, testSha256: hash(test) };
  } catch {
    return { status: "inconclusive" };
  }
}
