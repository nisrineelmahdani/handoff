import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { compare } from "./compare.mjs";
import { matchesRevision, verify } from "./verify-fix.mjs";
import { webhookTest } from "./webhook-contract.mjs";

const suite = webhookTest.content;
const buggy = `export function handleWebhook(records, event) {
  const record = { id: records.length, eventId: event.id };
  records.push(record);
  return record;
}`;

test("identical buggy revisions fail verification", () => {
  assert.equal(compare(buggy, buggy, suite).status, "failed");
});

test("a handler that suppresses distinct events fails controls", () => {
  const broken = buggy.replace("const record", "if (records.length) return records[0]; const record");
  assert.equal(compare(buggy, broken, suite).status, "failed");
  assert.equal(compare(broken, buggy, suite).status, "inconclusive");
});

test("unapproved source, altered tests and empty tests cannot verify", () => {
  assert.equal(verify(buggy, buggy, suite).status, "inconclusive");
  for (const changed of ["", suite.replace("test(", "test.skip("), suite + "// changed"]) {
    assert.equal(compare(buggy, buggy, changed).status, "inconclusive");
  }
});

test("syntax, import, timeout and unrelated failures are inconclusive", () => {
  const unrelated = buggy.replace("event.id", "null");
  assert.equal(compare(unrelated, buggy, suite).status, "inconclusive");
  assert.equal(compare(buggy, unrelated, suite).status, "failed");
  for (const source of ["export {", 'import "./missing.mjs";', buggy + "while(true){}"]) {
    assert.equal(compare(source, buggy, suite, 750).status, "inconclusive");
    assert.equal(compare(buggy, source, suite, 750).status, "inconclusive");
  }
});

test("changing either SHA, repository, PR number or state invalidates the run", () => {
  const repo = { id: 10 };
  const pr = { state: "open", number: 2, head: { repo, sha: "a" },
    base: { repo, sha: "b", ref: "demo/duplicate-webhook" } };
  const target = { repository: 10, number: 2, base: "b", head: "a" };
  assert.ok(matchesRevision(pr, target));
  for (const change of [{ head: "c" }, { base: "c" }, { number: 3 }, { repository: 11 }]) {
    assert.equal(matchesRevision(pr, { ...target, ...change }), false);
  }
  assert.equal(matchesRevision({ ...pr, state: "closed" }, target), false);
});

// CI downloads the two immutable public source blobs. Neither handler is shipped here.
if (process.env.DEMO_SOURCES) {
  test("real demo handlers reproduce and resolve the duplicate assertion", () => {
    const read = name => readFileSync(join(process.env.DEMO_SOURCES, name, "webhook.mjs"));
    const before = read("before");
    const after = read("after");
    const result = verify(before, after, suite);
    console.log(result);
    assert.equal(result.status, "verified");
    assert.equal(result.before.records, 2);
    assert.equal(result.after.records, 1);
    assert.equal(compare(after, after, suite).status, "not_reproduced");
  });
}
