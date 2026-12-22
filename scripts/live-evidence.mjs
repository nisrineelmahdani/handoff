// Opt-in, loopback-only observation. Never click publish, dispatch, cloud or approval actions.
import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {mkdirSync} from "node:fs";

const origin = "http://127.0.0.1:3000";
const number = process.env.HANDOFF_OBSERVE_PR;
assert.match(number ?? "", /^[1-9][0-9]{0,9}$/);
const browser = await chromium.launch({channel:"chrome"});
const dir = ".handoff/ux/live";
mkdirSync(dir,{recursive:true});
const page = await browser.newPage({viewport:{width:1440,height:1050}});
page.setDefaultTimeout(120000);
const errors=[];
page.on("pageerror",err=>errors.push(err.name));
await page.route("**/*",route=>{
  const req=route.request();
  const url=new URL(req.url());
  if (url.origin!==origin || (req.method()!=="GET" &&
    !(url.pathname==="/pipeline/start/webhook" || (url.pathname==="/api/github" &&
      ["attach","inspect"].includes(req.postDataJSON().action))))) {
    errors.push("Unexpected request");
    return route.abort();
  }
  return route.continue();
});
const click=name=>page.getByRole("button",{name,exact:true}).click();
async function capture(stage){
  for(const width of [1440,390]){
    await page.setViewportSize({width,height:width===390?844:1050});
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true)))));
    await page.screenshot({path:dir+"/"+stage+"-"+width+".png",fullPage:true,animations:"disabled"});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  await page.setViewportSize({width:1440,height:1050});
}
try {
  await page.goto(origin);
  await page.locator("#logs").waitFor();
  await capture("intake");
  await page.getByLabel("Repository",{exact:true}).selectOption("GitHub");
  await click("Load demo incident");
  await click("Analyze incident");
  await page.getByText("Proposed repair",{exact:true}).waitFor();
  await capture("active");
  await page.getByText("2 records",{exact:true}).waitFor();
  await page.getByText("1 record",{exact:true}).waitFor();
  const id=await page.evaluate(()=>sessionStorage.getItem("handoff.run"));
  assert(id);
  console.log("Case",id);
  await capture("comparison");
  await page.getByText("AI second opinion",{exact:true}).click();
  console.log("Chrome model availability",await page.evaluate(async()=>await window.LanguageModel?.availability() ?? "unavailable"));
  await click("Analyze on device");
  await page.getByText(/On-device AI (unavailable|·)/).first().waitFor();
  console.log(await page.getByText(/On-device AI (unavailable|·)/).first().innerText());
  await click("Review cloud request");
  await page.getByText("Only the synthetic case and patch below will be sent to Firebase AI.").waitFor();
  console.log("Cloud AI payload approved:",false,"provider unavailable:",
    await page.getByRole("button",{name:"Approve and send"}).isDisabled());
  await click("Cancel");
  await page.locator("#link-pr").fill(number);
  const attached=page.waitForResponse(r=>r.url()===origin+"/api/github");
  await click("Link and inspect");
  const result=await (await attached).json();
  if(result.error) throw new Error(result.error);
  const link=result.remote;
  console.log(JSON.stringify({number:link.number,head:link.head,verification:link.verification,
    review:link.review,score:link.score,pending:link.pending,run:link.run,gate:link.gate}));
  assert.equal(link.number,Number(number));
  assert.equal(link.readOnly,true);
  if(link.review==="reviewed") assert.equal(link.reviewedHead,link.head);
  await page.getByText("GitHub evidence",{exact:true}).waitFor();
  await capture("linked");
  await page.reload();
  await page.getByText("Last recorded GitHub evidence",{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>sessionStorage.getItem("handoff.run")),id);
  assert.deepEqual(errors,[]);
  console.log("Restored same case without a remote write");
} finally {await browser.close();}
