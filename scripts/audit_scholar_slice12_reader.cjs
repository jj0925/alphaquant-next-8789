/* Browser verification of the private Slice 1.2 reader. */
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {createHash}=require("node:crypto");
const {chromium}=require(process.env.AQ_PLAYWRIGHT_MODULE||"playwright");
const sha=bytes=>createHash("sha256").update(bytes).digest("hex");
const folder=path.resolve(__dirname,process.argv.includes("--diagnostic")?"../runs/scholar-slice12":"../runs/scholar-slice12/acceptance-retry");
const url=fs.readFileSync(path.join(folder,"review-url.txt"),"utf8").trim();

async function test() {
  const browser=await chromium.launch({headless:true,executablePath:process.env.AQ_BROWSER||undefined});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:"reduce"});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    const denied=await page.request.get(new URL("/api/revision",url).href);
    assert.equal(denied.status(),403);
    const initial=page.waitForResponse(r=>r.url().endsWith("/api/revision")&&r.ok());
    await page.goto(url);
    const view=await (await initial).json();
    assert.equal(view.version,"srp.v0.2.2");
    await page.locator("#publication:not([hidden])").waitFor();
    const checked=[];
    if(view.content){
      await page.getByRole("heading",{name:view.content.title,exact:true}).waitFor();
      assert.equal(await page.locator("#paper > section[id^=chapter-]").count(),8);
      await page.getByText("展開研究定位與方法",{exact:true}).click();
      assert.equal(await page.locator(".overview-fold dl").isVisible(),true);
      await page.getByText("展開研究定位與方法",{exact:true}).click();
      await page.screenshot({path:path.join(folder,"reader-desktop.png")});
      const native=page.locator(".research-visual");
      if(await native.count()){
        await native.first().scrollIntoViewIfNeeded();
        assert.ok(await native.first().locator("tbody tr").count()>0);
        await page.screenshot({path:path.join(folder,"reader-results.png")});
      }
      const cite=page.locator("#paper button.cite").first();
      await cite.click();
      await page.getByRole("dialog").waitFor();
      await page.screenshot({path:path.join(folder,"reader-evidence.png")});
      await page.keyboard.press("Escape");
      assert.ok(await cite.evaluate(node=>node===document.activeElement));

      for(const artifact of view.artifacts){
        const endpoint="/api/artifact/"+artifact.id;
        assert.equal((await page.request.get(new URL(endpoint,url).href)).status(),403);
        const material=page.locator(".artifact-item").filter({has:page.getByRole("heading",{name:artifact.title,exact:true})});
        const waiting=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.ok());
        await material.getByRole("button",{name:"預覽實際內容"}).click();
        const payload=await (await waiting).body();
        assert.equal(sha(payload),artifact.sha256);
        if(artifact.kind==="dataset"){
          await material.locator(".artifact-preview table").waitFor();
          assert.equal(await material.locator(".artifact-preview tbody tr").count(),artifact.row_count);
          assert.equal(await material.locator(".artifact-preview th").count(),artifact.fields.length);
        } else await material.locator(".artifact-preview img").waitFor();
        const loading=page.waitForEvent("download");
        await material.getByRole("link",{name:"下載實際檔案"}).click();
        assert.equal(sha(fs.readFileSync(await (await loading).path())),artifact.sha256);
        await page.screenshot({path:path.join(folder,"reader-artifact.png")});
        checked.push(artifact.id);
      }
      await page.getByRole("button",{name:"研究過程"}).click();
    } else {
      await page.getByRole("heading",{name:"研究尚未封存",exact:true}).waitFor();
      if(view.draft_preview){
        await page.getByText("閱讀退回的作者草稿",{exact:true}).click();
        assert.ok(await page.locator(".draft-reader h4").count()>0);
        await page.getByText("閱讀退回的作者草稿",{exact:true}).click();
      }
    }
    await page.getByRole("heading",{name:"研究怎麼形成",exact:true}).waitFor();
    assert.equal(await page.getByText("返回 undefined 組紀錄",{exact:true}).count(),0);
    for(const ev of view.timeline.filter(event=>event.tool==="table" && Number.isInteger(event.data?.rows))){
      const row=page.locator("#activity-"+ev.event);
      await row.getByText("資料表共 "+new Intl.NumberFormat("zh-TW").format(ev.data.rows)+" 筆紀錄",{exact:false}).waitFor();
      await row.getByText("工具參數與來源",{exact:true}).click();
      assert.match(await row.locator("pre").textContent(),new RegExp('"rows": '+ev.data.rows));
      await row.getByText("工具參數與來源",{exact:true}).click();
    }
    const successes=page.getByText("查看這次查詢的實際結果",{exact:true});
    if(await successes.count()){
      await successes.first().click();
      assert.ok(await page.locator(".research-journal tbody tr").count()>0);
      await successes.first().scrollIntoViewIfNeeded();
    }
    await page.screenshot({path:path.join(folder,"reader-timeline.png")});
    await page.getByText("Prompt 與模型配置",{exact:true}).click();
    await page.getByText("查看這一輪實際送出的完整輸入",{exact:true}).click();
    const first=await page.locator("#prompt-effective").textContent();
    assert.match(first,/一次性驗收 Brief/);
    const rounds=view.inspector.rounds.length;
    const last=rounds-1;
    await page.locator("#prompt-round").selectOption(String(last));
    if(!view.inspector.rounds[last].redactions){
      assert.equal(sha(await page.locator("#prompt-effective").textContent()),view.inspector.rounds[last].sha256);
    }
    await page.getByText("與 Slice 1.1 指引比較",{exact:true}).click();
    assert.ok(await page.locator(".diff-add").count()>0);
    await page.locator(".inspector").scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(folder,"reader-prompt.png")});

    const mobile=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,reducedMotion:"reduce"});
    mobile.on("pageerror",e=>errors.push(e.message));
    await mobile.goto(url);
    await mobile.locator("#publication:not([hidden])").waitFor();
    assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await mobile.screenshot({path:path.join(folder,"reader-mobile.png")});
    if(view.content) await mobile.getByRole("button",{name:"研究過程"}).click();
    await mobile.getByText("Prompt 與模型配置",{exact:true}).click();
    assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    const result={verified:true,version:view.version,revision:view.submission,desktop:[1440,1000],mobile:[390,844],
                  trace_events:view.timeline.length,model_receipts:rounds,download_sha_verified:checked};
    fs.writeFileSync(path.join(folder,"browser-verification.json"),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally {await browser.close();}
}
test().catch(e=>{console.error(e);process.exitCode=1;});
