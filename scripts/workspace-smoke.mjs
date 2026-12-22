import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {mkdirSync} from "node:fs";

const output = ".handoff/ux";
mkdirSync(output,{recursive:true});
const browser = await chromium.launch({channel:"chrome"});
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:width===390?844:1000}});
    const origin = "http://127.0.0.1:3000";
    const errors = [];
    page.setDefaultTimeout(25000);
    page.on("pageerror",e=>errors.push(e.message));
    await page.route("**/*",route=>{
      const req=route.request();
      if(new URL(req.url()).origin !== origin || req.postData()?.includes("evt_1")) {
        errors.push("Unexpected disclosure");
        return route.abort();
      }
      return route.continue();
    });
    const click = name=>page.getByRole("button",{name,exact:true}).click();
    const shot = async name=>{
      await page.evaluate(()=>window.scrollTo(0,0));
      await page.screenshot({path:output+"/"+name+"-"+width+".png",fullPage:true});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    };
    try {
      await page.goto(origin);
      await page.locator("#logs").waitFor();
      await shot("initial");
      await click("Load demo incident");
      await click("Analyze incident");
      await page.getByText("Duplicate webhook delivery",{exact:true}).waitFor();
      await page.getByText("Proposed repair",{exact:true}).waitFor();
      await shot("active");
      await page.getByText("Inspect complete patch").click();
      await shot("patch");
      await page.getByText("Inspect complete patch").click();
      await page.getByText("2 records",{exact:true}).waitFor();
      await page.getByText("1 record",{exact:true}).waitFor();
      await page.getByText(/Controls passed on both runs/).waitFor();
      const rail = page.getByRole("list", {name:"Incident progress"});
      assert.equal(await rail.locator("li").count(), 7);
      assert.equal(await rail.locator("li[aria-current=step]").count(), 1);
      const incident = await page.evaluate(()=>sessionStorage.getItem("handoff.run"));
      for (const id of ["analysis","repair","verification","run-title"]) {
        await rail.locator('a[href="#'+id+'"]').click();
        assert.equal(await page.evaluate(()=>location.hash), "#"+id);
        assert(await page.locator("#"+id).isVisible());
      }
      assert.equal(await page.evaluate(()=>sessionStorage.getItem("handoff.run")),incident);
      await shot("verification");
      await page.reload();
      await page.getByText("Review with GitHub",{exact:true}).click();
      await page.route("**/api/github",async route=>{
        const request=route.request().postDataJSON();
        assert.equal(request.action,"review");
        assert.deepEqual(Object.keys(request).sort(),["action","caseId","revision"]);
        await route.fulfill({status:503,json:{error:"Integration unavailable in this check"}});
      });
      await click("Prepare GitHub draft");
      await page.getByText("Integration unavailable in this check").waitFor();
      await click("Approve mock draft");
      await page.getByText("Simulated Greptile review").waitFor();
      await shot("approval");
      await click("Approve local regression check");
      await page.getByText("Fixed in the local fixture").waitFor();
      await shot("final");
      await click("Incidents");
      await page.getByRole("button",{name:/Webhook · Regression protection demonstrated/}).first().click();
      await page.getByText("Fixed in the local fixture").waitFor();
      assert.deepEqual(errors,[]);
      console.log(width,"passed");
    } catch(e) {
      console.log(errors, (await page.locator("body").innerText()).slice(-700));
      throw e;
    } finally {await page.close();}
  }
} finally {await browser.close();}
