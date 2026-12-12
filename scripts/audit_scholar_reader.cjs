/* Browser acceptance against the local read-only API and real stored Revision. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

const folder = path.resolve(__dirname, "../runs/scholar-slice01");
const url = fs.readFileSync(path.join(folder,"review-url.txt"),"utf8").trim();

async function inspect() {
  const browser=await chromium.launch({executablePath:process.env.AQ_BROWSER || undefined,headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:"reduce"});
    const errors=[];
    page.on("pageerror",err=>errors.push(err.message));
    const denied=await page.request.get(new URL("/api/revision",url).toString());
    assert.equal(denied.status(),403);
    const responsePromise=page.waitForResponse(r=>r.url().endsWith("/api/revision")&&r.ok());
    await page.goto(url);
    const backend=await (await responsePromise).json();
    await page.getByRole("heading",{name:backend.content.title,exact:true}).waitFor();
    assert.equal(await page.locator("#paper section").count(),8);
    assert.equal(await page.locator("#paper section h2").count(),8);
    assert.equal(backend.review,"pending_review");
    assert.equal(backend.publication,"private");
    assert.equal(await page.getByText("待科學審查",{exact:true}).count(),1);
    assert.equal(await page.getByText("尚未發布",{exact:true}).count(),1);
    await page.screenshot({path:path.join(folder,"reader-desktop.png")});

    const match=backend.evidence.verified_cells[0];
    const claim=backend.content.claims.find(c=>c.id===match.claim_id);
    const chip=page.getByRole("button",{name:"證據 "+claim.id.slice(1),exact:true}).first();
    await chip.click();
    const dialog=page.getByRole("dialog");
    await dialog.getByRole("heading",{name:claim.statement,exact:true}).waitFor();
    assert.ok(await dialog.locator("tr.matched").count()>0);
    const value=new Intl.NumberFormat("zh-TW",{maximumFractionDigits:12}).format(match.value);
    assert.ok(await dialog.getByRole("cell",{name:value,exact:true}).count()>0);
    await page.screenshot({path:path.join(folder,"reader-evidence.png")});
    await page.keyboard.press("Escape");
    assert.equal(await dialog.count(),0);
    assert.equal(await chip.evaluate(el=>el===document.activeElement),true);

    await page.getByRole("button",{name:"研究過程"}).click();
    await page.getByText("提交受阻，草稿已保留",{exact:true}).first().waitFor();
    await page.getByText("提交已封存",{exact:true}).waitFor();
    assert.ok(await page.getByText("這次為受控修復驗收",{exact:false}).count()>0);
    await page.getByText("查看這次草稿的研究限制",{exact:true}).last().click();
    await page.getByText("證據邊界：",{exact:false}).last().waitFor();
    await page.getByText("提交已封存",{exact:true}).scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(folder,"reader-repair.png")});

    const mobile=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,reducedMotion:"reduce"});
    await mobile.goto(url);
    await mobile.getByRole("heading",{name:backend.content.title,exact:true}).waitFor();
    assert.equal(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await mobile.screenshot({path:path.join(folder,"reader-mobile.png")});
    await mobile.getByRole("button",{name:"證據 "+claim.id.slice(1),exact:true}).first().click();
    await mobile.getByRole("dialog").waitFor();
    assert.equal(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await mobile.getByRole("button",{name:"關閉證據"}).click();
    assert.equal(errors.length,0,errors.join("\n"));
    const results={revision:backend.revision,title:backend.content.title,chapters:8,
                   mobile:[390,844],desktop:[1440,1000],unauthorized:403,
                   evidence:"real result cell displayed",repair:"rejected draft and sealed Revision visible",passed:true};
    fs.writeFileSync(path.join(folder,"browser-verification.json"),JSON.stringify(results,null,2));
    console.log(JSON.stringify(results));
  } finally {
    await browser.close();
  }
}

inspect().catch(error=>{console.error(error);process.exitCode=1;});
