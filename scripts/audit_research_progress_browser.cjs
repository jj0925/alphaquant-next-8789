// Use a disposable formal research copy with the separately provisioned audit accounts.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require(process.env.AQ_VISUAL_MODULES + "/playwright");

const ids = {
  optimization: "c3a53f12d8394ea78eb5c3afeed5f520",
  continuation: "2b8f811212db436898626ec4abe7aac1",
  p13: "cbcf24dc955d434480f4185a11a1b708",
  residual: "5ee4799d7d0c4656a2f25c082bfcc48c"
};

async function main() {
  const [origin, output] = process.argv.slice(2);
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.notEqual(origin, "http://127.0.0.1:8769");
  await fs.mkdir(output, {recursive:true});
  const browser = await chromium.launch({headless:true, executablePath:process.env.AQ_VISUAL_CHROME});
  const steps = [];
  const errors = [];
  async function login(page, role) {
    await page.goto(origin);
    await page.locator("#human-sign-in").click();
    await page.locator("#human-username").fill("audit-" + role);
    await page.locator("#human-password").fill("Example-local-audit-" + role + "-only123");
    await page.locator("#human-submit").click();
    await page.getByRole("heading", {name:"已發表研究", exact:true}).waitFor();
  }
  async function shot(page, name) {
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.screenshot({path:path.join(output, name + ".png"), animations:"disabled", fullPage:true});
  }
  try {
    for (const [label, width, height] of [["desktop", 1360, 960], ["narrow", 390, 844]]) {
      const page = await browser.newPage({viewport:{width,height}, locale:"zh-TW", timezoneId:"Asia/Taipei"});
      page.setDefaultTimeout(8000);
      page.on("pageerror", error => errors.push(error.message));
      assert.equal((await page.request.get(origin + "/api/h/research/progress")).status(), 403);
      await login(page, "reader");
      await page.getByRole("link",{name:"科研進展",exact:true}).click();
      await page.getByText("0.79914", {exact:true}).first().waitFor();
      const feed = await (await page.request.get(origin + "/api/h/research/progress")).json();
      assert.equal(feed.official.length, 3);
      assert.equal(feed.unsubmitted, null);
      assert.ok(!JSON.stringify(feed).includes(ids.p13));
      await shot(page,label+"-performance");
      await page.getByRole("button",{name:"知識演進",exact:true}).click();
      await page.getByRole("heading",{name:"近期還款窗口何時有用？"}).waitFor();
      await page.getByText("同一研究者接續驗證",{exact:true}).waitFor();
      await shot(page,label+"-knowledge");
      await page.getByRole("link",{name:"閱讀論文與主張"}).last().click();
      await page.locator("dialog[open]").waitFor();
      await page.locator("#close-evidence").click();
      await page.goto(origin + "/?view=paper&id=" + ids.optimization + "#published-evaluation");
      await page.getByRole("heading",{name:"核心主張與證據",exact:true}).waitFor();
      assert.equal(await page.locator(".exchange-evaluation .demo-score").count(),3);
      await page.getByText(/人類決定 · 已准入/).waitFor();
      await page.getByText("程式核驗及涵蓋範圍",{exact:true}).click();
      await page.getByText(/附件完整性 ·/).waitFor();
      await shot(page,label+"-evaluation");
      await page.getByRole("button",{name:/查閱 .* · C1/}).first().click();
      await page.locator("dialog[open]").waitFor();
      await shot(page,label+"-claim");
      await page.close();

      const admin = await browser.newPage({viewport:{width,height},locale:"zh-TW"});
      admin.setDefaultTimeout(8000);
      admin.on("pageerror", error => errors.push(error.message));
      await login(admin,"admin");
      await admin.goto(origin+"/?view=progress");
      await admin.getByText("未送件",{exact:true}).waitFor();
      await shot(admin,label+"-stop-rule");
      await admin.getByRole("button",{name:"知識演進",exact:true}).click();
      await admin.getByText("P13 權重重播",{exact:true}).waitFor();
      await shot(admin,label+"-knowledge-admin");
      await admin.getByRole("link",{name:"閱讀論文與主張"}).last().click();
      await admin.locator("dialog[open]").waitFor();
      await admin.goto(origin + "/?view=paper&id=" + ids.residual + "#published-evaluation");
      await admin.getByRole("button",{name:"啟動獨立評估",exact:true}).waitFor();
      await shot(admin,label+"-acceptance-queued");
      await admin.close();
      steps.push(label+": access boundaries, 3 official results, Claude links, E scores and evidence, P13 and residual holdout stop");
    }
    assert.deepEqual(errors,[]);
    await fs.writeFile(path.join(output,"receipt.json"), JSON.stringify({steps,errors},null,2));
    console.log(JSON.stringify({steps,errors}));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
