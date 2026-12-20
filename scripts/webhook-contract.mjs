export const webhookPath = "demo/duplicate-webhook/webhook.mjs";
export const webhookTest = {
  path: "demo/duplicate-webhook/webhook.test.mjs",
  content: `import test from "node:test";
import assert from "node:assert/strict";
import { handleWebhook } from "./webhook.mjs";

test("duplicate delivery", (t) => {
  const records = [];
  const first = handleWebhook(records, { id: "a" });
  const retry = handleWebhook(records, { id: "a" });
  t.diagnostic("records=" + records.length);
  assert.equal(records.length, 1, "duplicate-record-count");
  assert.equal(retry.id, first.id);
  assert.equal(records[0].eventId, "a");
});

test("distinct events", () => {
  const records = [];
  handleWebhook(records, { id: "a" });
  handleWebhook(records, { id: "b" });
  assert.deepEqual(records.map(record => record.eventId), ["a", "b"]);
  assert.notEqual(records[0].id, records[1].id);
});

test("first delivery", () => {
  const records = [];
  const first = handleWebhook(records, { id: "a" });
  assert.deepEqual(records, [first]);
  assert.equal(first.eventId, "a");
});
`,
};
