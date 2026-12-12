const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const http = require("node:http");
const { chromium } = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

const folder = path.resolve(process.env.AQ_REVIEW_OUTPUT || "runs/me/ui-preview");
const authKey = "alphaquant-local-review-key";

async function main() {
  const entry = new URL((await fs.readFile(path.join(folder, "review-url.txt"), "utf8")).trim());
  const token = entry.hash.slice(1);
  const origin = entry.origin;
  const checks = [];
  const record = name => checks.push(name);
  const browser = await chromium.launch({headless:true, executablePath:process.env.AQ_BROWSER});
  try {
    const page = await browser.newPage({viewport:{width:1366,height:900}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(entry.toString());
    await page.locator("#library-results .research-card").first().waitFor();
    assert.equal(await page.locator("#library-results .research-card").count(),8);
    assert.equal(await page.evaluate(name=>sessionStorage.getItem(name)?.length,authKey),32);
    assert.equal(new URL(page.url()).hash,"");
    record("Research index retains all eight studies and consumes the private fragment");

    await page.getByRole("link",{name:"研究知識庫"}).click();
    await page.getByText("12 份人類研究 · 23 個候選知識單元").waitFor();
    await page.getByRole("searchbox").fill("分期付款");
    await page.getByRole("button",{name:"搜尋",exact:true}).click();
    await page.getByText(/個命中的知識單元/).waitFor();
    assert.ok(await page.locator("#me-page .me-card").count() > 0);
    const citation = page.getByRole("button",{name:"查看來源證據"}).first();
    await citation.click();
    await page.locator("dialog[open]").getByRole("link",{name:"開啟 Kaggle 原文"}).waitFor();
    await page.getByRole("button",{name:"關閉證據"}).click();
    assert.ok(await citation.evaluate(node => node === document.activeElement));
    const table = page.getByLabel("資料表", {exact:true});
    if (await table.isVisible()) {
      await page.getByRole("searchbox").fill("");
      await table.selectOption("installments_payments");
      await page.getByRole("button",{name:"搜尋",exact:true}).click();
      await page.waitForFunction(()=>document.querySelector("#me-page [role=status]")?.textContent.includes("4 個"));
      assert.equal(await page.locator("#me-page .me-card").count(),4);
      assert.equal(await page.getByText("研究粒度",{exact:true}).count(),1);
    }
    await page.screenshot({path:path.join(folder, "me-memory-desktop.png")});
    record("Memory search returns candidate cards and source drawer restores focus");

    await page.getByRole("link",{name:"研究評估",exact:true}).click();
    await page.locator("#me-page .me-card").first().waitFor();
    assert.equal(await page.locator("#me-page .me-card").count(),8);
    const cases = await (await fetch(origin+"/api/me/evolution",{headers:{Authorization:"Bearer "+token}})).json();
    const completed = cases.cases.filter(item=>item.model_review.status==="awaiting_human_validation");
    const rendered = await page.locator("#me-page .me-card p").filter({hasText:/模型審稿\s+模型審稿待人工核對/}).count();
    assert.ok(rendered > 0 ? rendered <= completed.length : completed.length === 0);
    await page.getByRole("link",{name:"查看論文與審查"}).first().click();
    await page.getByRole("button",{name:"審查結果"}).waitFor();
    await page.locator("#me-case-panel .me-card").first().waitFor();
    const ev = page.locator("#me-case-panel").getByRole("button",{name:/證據 E/}).first();
    await ev.click();
    await page.locator("dialog[open]").waitFor();
    await page.getByRole("button",{name:"關閉證據"}).click();
    assert.ok(await ev.evaluate(node=>node===document.activeElement));
    if (completed.some(item=>item.case==="01-objective")) {
      await page.getByRole("heading",{name:"品質評分",exact:true}).waitFor();
      await page.getByRole("heading",{name:"審稿意見",exact:true}).waitFor();
    }
    record("Evolution and ARM share the archived facts and native Evidence drawer");

    await page.setViewportSize({width:390,height:844});
    await page.getByRole("link",{name:"人工覆核",exact:true}).click();
    await page.locator("#me-page .me-card").first().waitFor();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
    await page.getByText("記錄人工決定",{exact:true}).first().click();
    await page.getByLabel("操作者憑證").first().waitFor();
    await page.screenshot({path:path.join(folder,"me-review-mobile.png")});
    record("Mobile view fits and makes authorized controls discoverable");
    await page.getByRole("link",{name:"垃圾桶",exact:true}).click();
    await page.getByRole("heading",{name:"垃圾桶",exact:true}).waitFor();
    const rejected = cases.cases.filter(item=>item.rejection_notice);
    if (!rejected.length) await page.getByText("目前沒有正式退件。").waitFor();
    const paired = cases.cases.find(item=>item.reference_evaluation?.comparison.status==="observed_pair_pending_human_validation");
    if (paired) {
      await page.goto(origin+"/?"+new URLSearchParams({case:paired.case,panel:"evaluation"}));
      await page.getByRole("heading",{name:"本專案既有研究對照",exact:true}).waitFor();
      const card = page.locator(".me-card").filter({has:page.getByRole("heading",{name:"本專案既有研究對照",exact:true})});
      assert.equal(await card.getByText("模型審稿待人工核對",{exact:false}).count(),2);
      await card.locator("details summary").first().click();
      assert.ok(await card.locator("details[open] a").count()>0);
      await page.screenshot({path:path.join(folder,"e-reference-pair.png")});
      record("Paired E results expose an actual Memory query and linked prior references");
    }

    const route = origin+"/api/me/memory";
    assert.equal((await fetch(route)).status,403);
    assert.equal((await fetch(route,{headers:{Authorization:"Bearer wrong"}})).status,403);
    const authorized = await fetch(route,{headers:{Authorization:"Bearer "+token}});
    assert.equal(authorized.status,200);
    assert.equal(authorized.headers.get("cache-control"),"no-store");
    assert.ok(authorized.headers.get("content-security-policy").includes("frame-ancestors 'none'"));
    const data = await authorized.json();
    assert.ok(data.sources.every(source=>source.rights==="pending" && !("file" in source)));
    assert.ok(data.units.every(unit=>unit.evidence.every(ref=>!ref.file.includes("/") && !ref.file.includes("\\"))));
    const hostStatus = await new Promise((resolve,reject) => {
      const req = http.get(route,{headers:{Host:"alias.invalid",Authorization:"Bearer "+token}},
                           res=>{res.resume();resolve(res.statusCode);});
      req.on("error",reject);
    });
    assert.equal(hostStatus,403);
    assert.equal((await fetch(origin+"/api/me/decision",{method:"POST",
      headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},
      body:"{}"})).status,403);
    assert.deepEqual(errors,[]);
    record("Private APIs reject missing token, incorrect host and reader-only writes");
    await fs.writeFile(path.join(folder,"me-browser-verification.json"), JSON.stringify({checks},null,2));
    console.log(JSON.stringify({checks}));
  } finally {
    await browser.close();
  }
}

main().catch(error=>{
  console.error(String(error).replace(/#[A-Za-z0-9_-]{32}/g,"#[redacted]"));
  process.exitCode=1;
});
