import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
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
  await page.addInitScript(() => { Reflect.deleteProperty(globalThis, "LanguageModel"); });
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
  await click("Generate draft locally");
  await page.getByText("Local evidence report", {exact:true}).waitFor();
  assert.doesNotMatch(await page.locator("#issue-draft").inputValue(), /private-marker/);
  console.log("Local masking, comparison, triage and request privacy passed");

  await page.goto(origin);
  await page.locator("#logs").fill('File "/srv/calc.py", line 2, in ratio\nZeroDivisionError: private-marker');
  await page.locator("#preview-redaction-action").click();
  const field = page.locator("#redaction-preview");
  await field.focus();
  await field.evaluate(el => el.setSelectionRange(el.value.length, el.value.length));
  for (let i = 0; i < "private-marker".length; i++) await field.press("Shift+ArrowLeft");
  await click("Mask selection");
  await page.getByRole("status").filter({hasText:"1 masked. 1 total."}).waitFor();
  assert.match(await field.inputValue(), /MANUALLY_REDACTED/);
  await click(/Done masking/);
  await click("Generate draft locally");
  await page.getByText("More actions", { exact:true }).click();
  await click("Suggest a fix");
  await page.getByLabel("Paste a code excerpt").check();
  await page.locator("#fix-path").fill("calc.py");
  await page.locator("#fix-excerpt").fill("def ratio(x):\n    return 1 / x");
  await click("Identify affected functions");
  await page.getByText(/Possible affected function ratio/).waitFor();
  await click("Check for a local repair");
  await page.getByText(/No supported local repair/).waitFor();
  assert.deepEqual(leaks, []);
  await click("Propose with on-device AI");
  await page.getByText(/On-device proposal unavailable/).waitFor();
  console.log("Provider unavailable, manual masking and general source inspection passed");

  await page.goto(origin);
  await page.setViewportSize({width:390,height:844});
  await page.locator("#logs").fill(readFileSync("demo/null-profile/incident.log", "utf8"));
  await page.locator("#preview-redaction-action").click();
  await click(/Done masking/);
  await click("Generate draft locally");
  assert.match(await page.locator("#issue-draft").inputValue(), /Why did the handler receive None/);
  await page.getByText("More actions", { exact:true }).click();
  await click("Suggest a fix");
  await page.getByLabel("Paste a code excerpt").check();
  await page.locator("#fix-path").fill("demo/null-profile/profile.py");
  await page.locator("#fix-excerpt").fill(readFileSync("backend/fixtures/profile.py", "utf8"));
  await click("Check for a local repair");
  await page.getByText(/PROFILE_REQUIRED/).first().waitFor();
  console.log("Profile report and scoped repair passed without a cloud call");
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth), true);
  await click("Review fix request");
  const dialog = page.getByRole("dialog");
  await dialog.getByText("Review Markdown before sending").waitFor();
  await dialog.getByRole("button", {name:"Cancel"}).click();
  await dialog.waitFor({state:"hidden"});
  await page.setViewportSize({width:1280,height:900});

  for (const name of ["Duplicate webhook delivery", "Missing Python profile", "Checkout timeout and retry"]) {
    if (name === "Missing Python profile") await click("Verify this exact patch locally");
    else await click("Resolution lab");
    const lab = page.frameLocator('iframe[title="Resolution lab"]');
    const run = label => lab.getByRole("button", { name: label }).click();
    await run("Run " + name.toLowerCase());
    if (name === "Missing Python profile") await lab.getByText(/Requested patch SHA-256/).waitFor();
    await run("Approve mock draft");
    await lab.getByText(/Mock Greptile · fixture score/).waitFor();
    await run("Approve local regression check");
    await lab.getByText("Regression protection demonstrated", { exact: true }).waitFor();
    await lab.getByText(/CI evidence · protected/).click();
    await lab.getByText(/"status": "failed"/).waitFor();
    await click("Resolution lab");
    assert.match(await page.locator("#issue-draft").inputValue(), /Why did the handler receive None/);
    assert.equal(page.url(), origin + "/");
    console.log(name, "· local approval and CI replay passed");
  }
  assert.deepEqual(leaks, []);
  const requests = [];
  await page.route("**/api/github", async route => {
    const body = route.request().postDataJSON();
    requests.push(body.action);
    const location = {base:"main",path:"demo/null-profile/profile.py",sha:"a".repeat(40),repository:"sample/desk"};
    const replies = {
      status:{...location,login:"operator"},
      fetch:{...location,excerpt:readFileSync("backend/fixtures/profile.py","utf8")},
      review:{...location,proof:"mock-proof",title:"Proposed correction",description:"Mock report",diff:body.patch},
    };
    if (!Object.hasOwn(replies,body.action)) return route.abort();
    await route.fulfill({json:replies[body.action]});
  });
  await page.getByLabel("GitHub file",{exact:true}).check();
  await click("Check GitHub access");
  await page.locator("#github-file").fill("demo/null-profile/profile.py");
  await click("Fetch GitHub file");
  await page.getByText(/Using .*profile.py/).waitFor();
  await click("Check for a local repair");
  await click("Review draft PR");
  await dialog.getByText("Proposed correction").waitFor();
  await dialog.getByRole("button",{name:"Cancel"}).click();
  await dialog.waitFor({state:"hidden"});
  assert.deepEqual(requests,["status","fetch","review"]);
  console.log("Mobile layout, disclosure cancellation and mocked GitHub review passed");
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
