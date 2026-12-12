const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const {chromium} = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");
const folder=path.resolve(__dirname,"../runs/scholar-architecture-goal");
const privateURL=fs.readFileSync(path.join(folder,"review-url.txt"),"utf8").trim();
const sha=value=>createHash("sha256").update(value).digest("hex");

async function verify() {
  const browser=await chromium.launch({headless:true,executablePath:process.env.AQ_BROWSER||undefined});
  try {
    const desktop=await browser.newPage({viewport:{width:1440,height:1000}});
    const mobile=await browser.newPage({viewport:{width:390,height:844}});
    const errors=[];
    for(const page of [desktop,mobile]) page.on("pageerror",error=>errors.push(error.message));
    const anonymous=await desktop.request.get(new URL("/api/revision",privateURL).href);
    assert.equal(anonymous.status(),403);
    await desktop.goto(privateURL);
    await desktop.locator("#research-library:not([hidden])").waitFor();
    assert.equal(await desktop.locator(".research-card").count(),8);
    const links=await desktop.locator(".research-card-link").evaluateAll(items=>items.map(x=>x.href));
    const records=[];
    for(const link of links){
      const awaited=desktop.waitForResponse(response=>response.url().includes("/api/revision?case=") && response.ok());
      await desktop.goto(link);
      const record=await (await awaited).json();
      await desktop.locator("#publication:not([hidden])").waitFor();
      await desktop.locator("#library-back").waitFor();
      if(record.content){
        assert.equal(await desktop.locator("#paper > section[id^=chapter-]").count(),8);
        const citation=desktop.locator("#paper button.cite").first();
        if(await citation.count()){
          await citation.click();
          await desktop.getByRole("dialog").waitFor();
          await desktop.keyboard.press("Escape");
          assert.ok(await citation.evaluate(node=>node===document.activeElement));
        }
        for(const artifact of record.artifacts){
          const card=desktop.locator(".artifact-item").filter({hasText:artifact.title});
          const received=desktop.waitForResponse(r=>r.url().endsWith("/api/artifact/"+artifact.id)&&r.ok());
          await card.getByRole("button",{name:"預覽實際內容"}).click();
          const response=await received;
          assert.equal(sha(await response.body()),artifact.sha256);
          assert.equal((await desktop.request.get(response.url())).status(),403);
          const download=desktop.waitForEvent("download");
          await card.getByRole("link",{name:"下載實際檔案"}).click();
          assert.equal(sha(fs.readFileSync(await (await download).path())),artifact.sha256);
        }
        await desktop.getByRole("button",{name:"研究過程"}).click();
      } else if(record.draft_preview){
        await desktop.getByText("閱讀退回的作者草稿",{exact:true}).click();
        assert.ok(await desktop.locator(".draft-reader h4").count()>0);
      }
      await desktop.getByText("Prompt 與模型配置",{exact:true}).click();
      assert.ok(record.inspector.diff.includes("v0.2.3/exchange.md"));
      for(let i=0;i<record.inspector.rounds.length;i++){
        await desktop.locator("#prompt-round").selectOption(String(i));
        const text=await desktop.locator("#prompt-effective").textContent();
        if(!record.inspector.rounds[i].redactions) assert.equal(sha(text),record.inspector.rounds[i].sha256);
      }
      records.push({case:record.case,revision:record.submission,artifact_count:record.artifacts.length,rounds:record.inspector.rounds.length});
    }
    await mobile.goto(privateURL);
    await mobile.locator("#research-library:not([hidden])").waitFor();
    for(const link of links){
      await mobile.goto(link);
      await mobile.locator("#publication:not([hidden])").waitFor();
      await mobile.locator("#library-back").waitFor();
      assert.ok(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    if(links.length){
      await desktop.goto(links.at(-1));
      await desktop.locator("#publication:not([hidden])").waitFor();
      await desktop.screenshot({path:path.join(folder,"reader-desktop.png")});
      await mobile.screenshot({path:path.join(folder,"reader-mobile.png")});
    }
    assert.deepEqual(errors,[]);
    const result={pass:true,authorized_cases:records,desktop:[1440,1000],mobile:[390,844]};
    fs.writeFileSync(path.join(folder,"browser-verification.json"),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally {await browser.close();}
}

verify().catch(error=>{console.error(String(error).replace(/#[A-Za-z0-9_-]{32}/g,"#[redacted]"));process.exitCode=1;});
