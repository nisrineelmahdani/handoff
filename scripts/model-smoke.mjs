// Exercise consent and fallback with all outbound browser traffic blocked.
import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {mkdirSync} from "node:fs";

const origin = "http://127.0.0.1:3000";
const browser = await chromium.launch({channel:"chrome"});
const dir = ".handoff/ux/ai";
mkdirSync(dir,{recursive:true});
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:width===390?844:1000}});
    const errors = [];
    page.on("pageerror",error=>errors.push(error.name));
    await page.route("**/*", route=>{
      const req=route.request();
      if(new URL(req.url()).origin!==origin || req.postData()?.includes("test-private")) {
        errors.push("Unexpected disclosure");
        return route.abort();
      }
      return route.continue();
    });
    const click=name=>page.getByRole("button",{name,exact:true}).click();
    const shot=async name=>{
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:dir+"/"+name+"-"+width+".png",fullPage:true});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };
    await page.addInitScript(()=>Reflect.deleteProperty(globalThis,"LanguageModel"));
    await page.goto(origin);
    const mode=page.getByLabel("AI mode",{exact:true});
    await mode.selectOption("Cloud");
    await click("Load demo incident");
    await click("Analyze incident");
    await page.getByText("Review before sending").waitFor();
    await shot("consent");
    await click("Cancel");
    await mode.selectOption("Hybrid");
    await click("Analyze incident");
    await page.getByText("Review before sending").waitFor();
    await click("Continue locally");
    await page.getByText(/Controls passed on both runs/).waitFor();
    await shot("fallback");
    await click("Back to workspace");
    await mode.selectOption("Cloud");
    await page.locator("#logs").fill("POST /api/parse 500\nAuthorization: Bearer test-private");
    await click("Analyze incident");
    await page.getByRole("button",{name:/Done masking/}).click();
    await page.getByText("Add source code").click();
    await page.locator("#model-path").fill("src/parser.py");
    await page.locator("#model-excerpt").fill("def parse(x): return int(x)");
    await click("Analyze · Cloud");
    await page.getByText("Review before sending").waitFor();
    assert.doesNotMatch(await page.locator(".inference pre").innerText(),/test-private/);
    await click("Continue locally");
    await page.locator("#issue-draft").waitFor();
    assert.deepEqual(errors,[]);
    console.log(width,"consent, hybrid fallback, masked incident passed");
    await page.close();
  }
} finally {await browser.close();}
