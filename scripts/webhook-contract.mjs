import { readFileSync } from "node:fs";
export const webhookPath = "demo/duplicate-webhook/webhook.mjs";
export const webhookTest = {
  path: "demo/duplicate-webhook/webhook.test.mjs",
  content: readFileSync(new URL("../demo/duplicate-webhook/webhook.test.mjs", import.meta.url), "utf8"),
};
