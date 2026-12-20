import { chromium } from "playwright-core";
import assert from "node:assert/strict";

const origin = process.env.HANDOFF_TEST_ORIGIN || "http://127.0.0.1:3000";
if (!/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(origin)) throw Error("Local test origin required");
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(16000);
  const leaks = [];
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/*", route => {
    const request = route.request();
    if ((request.url() + (request.postData() || "")).includes("private-marker")) leaks.push(request.method());
    return new URL(request.url()).origin === origin ? route.continue() : route.abort();
  });
  const click = name => page.getByRole("button", { name }).click();
  await page.goto(origin);
  await page.locator("#logs").fill("POST /api/test 500\nAuthorization: Bearer private-marker");
  await page.locator("#baseline-logs").evaluate(el => el.closest("details").open = true);
  await page.locator("#baseline-logs").fill("POST /api/test 200");
  await page.locator("#preview-redaction-action").click();
  assert.match(await page.locator("#redaction-preview").inputValue(), /\[REDACTED_TOKEN\]/);
  await page.getByText("First change at line 1").waitFor();
  await click(/Done masking/);
  await page.locator("summary").filter({ hasText: "Local incident analysis" }).click();
  await page.getByText(/Provisional severity/).waitFor();
  assert.deepEqual(leaks, []);
  console.log("Local masking, comparison, triage and request privacy passed");

  for (const name of ["Duplicate webhook delivery", "Missing Python profile", "Checkout timeout and retry"]) {
    await page.goto(origin + "/pipeline");
    await click("Run " + name.toLowerCase());
    await click("Approve mock draft");
    await page.getByText(/Mock Greptile · fixture score/).waitFor();
    await click("Approve local regression check");
    await page.getByText("Regression protection demonstrated", { exact: true }).waitFor();
    await page.getByText(/CI evidence · protected/).click();
    await page.getByText(/"status": "failed"/).waitFor();
    console.log(name, "· local approval and CI replay passed");
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
