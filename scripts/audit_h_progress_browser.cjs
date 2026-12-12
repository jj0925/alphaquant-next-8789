// Run only against a stage copy paired with the Research MVP audit accounts.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.AQ_VISUAL_MODULES + "/playwright");
const [origin, output] = process.argv.slice(2);
const strongest = "c3a53f12d8394ea78eb5c3afeed5f520";
const residual = "5ee4799d7d0c4656a2f25c082bfcc48c";
const prior = "1ee5178bf6fa454eabb4d47d58b46937";

async function main() {
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.ok(!origin.endsWith(":8769") && !origin.endsWith(":8771"));
  await fs.mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,executablePath:process.env.AQ_VISUAL_CHROME});
  const result=[];
  const errors=[];
  try {
    for (const [label,width,height,role] of [["desktop",1440,1000,"admin"],["narrow",390,860,"reader"]]) {
      const page=await browser.newPage({viewport:{width,height},locale:"zh-TW",timezoneId:"Asia/Taipei",hasTouch:width<600});
      page.setDefaultTimeout(8000);
      page.on("pageerror", e=>errors.push(e.message));
      const shot = async (name,fullPage=true) => {
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
        await page.screenshot({path:path.join(output,label+"-"+name+".png"),fullPage,animations:"disabled"});
      };
      assert.equal((await page.request.get(origin+"/api/h/research/progress-v2")).status(),403);
      await page.goto(origin+"/?view=progress");
      await page.locator("#human-sign-in").click();
      await page.locator("#human-username").fill("audit-"+role);
      await page.locator("#human-password").fill("Example-local-audit-"+role+"-only123");
      await page.locator("#human-submit").click();
      await page.locator(".hp-big-score").getByText("0.79914", {exact:true}).waitFor();
      await page.getByText("TabM 單模 0.78770，加入融合後開發五折平均 +0.0002136。",{exact:true}).waitFor();
      await shot("overview");
      await shot("first-screen",false);
      const pins=page.locator(".hp-pin");
      assert.equal(await pins.count(),3);
      if (role==="admin") await pins.first().hover();
      else await pins.first().tap();
      await page.locator(".hp-plot-readout").getByText(/59097625/).waitFor();
      await page.locator(".hp-stage-summary").getByRole("link",{name:"九分支加入 XGBoost"}).waitFor();
      const bestSource = page.locator(".hp-recipe").getByRole("link",{name:/等權混合與提交選擇/}).last();
      const href = await bestSource.getAttribute("href");
      assert.match(href, /piece=P13/);
      await bestSource.click();
      await page.waitForURL(/view=memory.*piece=P13/);
      await page.getByRole("heading",{name:/等權混合與提交選擇/}).first().waitFor();
      await page.goBack();
      await page.locator(".hp-big-score").waitFor();
      await page.getByRole("button",{name:"Holdout",exact:true}).click();
      if (role==="admin") {
        assert.equal(await page.locator(".hp-pin-loss").count(),1);
        await page.locator(".hp-pin-loss").click();
        await page.locator(".hp-plot-readout").getByText(/未送 Kaggle/).waitFor();
        await page.locator(".hp-plot-readout").getByRole("link",{name:"原核驗收據"}).waitFor();
        await shot("holdout");
        const bank=await (await page.request.get(origin+"/api/h/research/progress-v2")).json();
        assert.equal(bank.research.find(x=>x.id===residual).status.governance,"等待人工處置");
        assert.equal(bank.research.find(x=>x.title.includes("分母查核")).status.governance,"等待評估");
        await page.getByRole("button",{name:"科研驗證",exact:true}).click();
        await page.getByRole("button",{name:/P13 Weight Replay/}).click();
        await page.locator(".hp-proof").getByText(/246,008/).waitFor();
        await shot("negative-knowledge");
      } else {
        const bank=await (await page.request.get(origin+"/api/h/research/progress-v2")).json();
        assert.ok(!JSON.stringify(bank).includes(residual));
        assert.equal(await page.locator(".hp-stop").count(),0);
      }
      await page.locator(".hp-activity-index").getByRole("button",{name:/近期還款窗口為何看似無效/}).click();
      await page.locator(".hp-edge-list").getByText("作者提出修正",{exact:true}).waitFor();
      const edge=page.locator(".hp-edge-list").getByRole("link",{name:/逐折期數/});
      assert.match(await edge.getAttribute("href"), new RegExp(prior));
      await shot("knowledge");
      await edge.click();
      await page.waitForURL(/claim=C2/);
      await page.locator("dialog[open]").waitFor();
      const published=await page.request.get(origin+"/api/h/research/record?id="+strongest);
      assert.equal(published.status(),200);
      result.push(label + ": " + role + ", actual ranking, graph and touchscreen/hover, P13, Claude and author sources, ACL");
      await page.close();
    }
    assert.deepEqual(errors,[]);
    await fs.writeFile(path.join(output,"receipt.json"),JSON.stringify({result,errors},null,2));
    console.log(JSON.stringify({result,errors}));
  } finally {
    await browser.close();
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
