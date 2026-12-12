"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
const path=require("node:path");
const {chromium}=require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const [, , mode, origin, folder]=process.argv;
  await fs.mkdir(folder,{recursive:true});
  const browser=await chromium.launch({channel:"chrome",headless:true});
  try {
    const profiles=[{label:"desktop",viewport:{width:1360,height:900}},{label:"mobile",viewport:{width:390,height:844},isMobile:true,hasTouch:true}];
    for (const {label,...layout} of profiles) {
      const state=path.join(folder,"browser-session-"+label+".json");
      const context=await browser.newContext({...layout,ignoreHTTPSErrors:true,
        ...(mode==="offline" ? {storageState:state}:{})});
      const page=await context.newPage();
      const errors=[];
      page.on("pageerror",e=>errors.push(e.message));
      await page.goto(origin);
      if (mode==="online") {
        await page.locator("#human-sign-in").click();
        await page.locator("#human-username").fill("hybrid-reader");
        await page.locator("#human-password").fill("Hybrid-example-reader123456");
        await page.locator("#human-submit").click();
        await page.getByRole("heading",{name:"研究總覽"}).waitFor();
        await page.getByRole("link",{name:"個人科研空間"}).click();
        await page.getByRole("button",{name:"取得科研連線"}).waitFor();
        await page.getByText(/後端已連線/).waitFor();
        await context.storageState({path:state});
      } else {
        await page.getByRole("heading",{name:"研究總覽"}).waitFor();
        await page.getByText(/後端離線.*最後同步/).waitFor();
        assert.equal(await page.getByRole("link",{name:"個人科研空間"}).isVisible(),false);
        await page.getByRole("link",{name:"研究評估"}).click();
        await page.getByRole("heading",{name:"研究評估"}).waitFor();
        await page.getByRole("link",{name:/可同步的發表研究/}).click();
        await page.getByRole("heading",{name:"可同步的發表研究"}).waitFor();
        await page.locator("#published-evaluation").waitFor();
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
      await page.screenshot({path:path.join(folder,mode+"-"+label+".png")});
      assert.deepEqual(errors,[]);
      await context.close();
    }
  } finally { await browser.close(); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
