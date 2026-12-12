"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {chromium} = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

async function testConnection(context, page, origin) {
  await page.evaluate(() => {
    let buffered = "";
    Object.defineProperty(navigator,"clipboard",{configurable:true,value:{
      writeText:async text => { buffered = text; },
      readText:async () => buffered,
    }});
  });
  const title = "Azure UI 連線驗收 " + Date.now();
  await page.locator(".formal-advanced summary").click();
  await page.getByLabel("研究方向（選填）").fill(title);
  await page.getByRole("button",{name:"取得科研連線"}).click();
  const field = page.getByRole("textbox",{name:"Agent 科研連結"});
  await field.waitFor();
  const row = page.locator(".formal-activity-row").filter({hasText:title});
  const invite = new URL(await field.inputValue());
  const token = invite.hash.slice(1);
  assert.equal(invite.origin,origin);
  assert.equal(invite.pathname,"/api/s/connect");
  const headers = {Authorization:"Bearer " + token};
  page.on("dialog",dialog => dialog.accept());
  try {
    await page.getByRole("button",{name:"複製連結"}).click();
    await page.getByText("已複製，可交給你的 Agent。").waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()) === invite.href,true);
    const solution = await context.request.get(origin + "/api/s/solution?id=home-aloan&revision=1",{headers});
    assert.equal(solution.status(),200);
    const {demonstrations} = await solution.json();
    const published = demonstrations[0].resources.find(item => item.id === "published-guide");
    assert.equal(new URL(published.url).origin,origin);
    assert.equal((await context.request.get(published.url,{headers})).status(),200);
    const statuses = await context.request.get(origin + "/api/s/submissions",{headers});
    assert.equal(statuses.status(),200);
    assert.deepEqual(await statuses.json(),[]);
  } finally {
    await row.getByRole("button",{name:"撤銷"}).click();
    await row.getByText("已撤銷").waitFor();
  }
  assert.equal((await context.request.get(invite.origin + invite.pathname,{headers})).status(),403);
  await page.reload();
  await page.getByRole("heading",{name:"個人科研空間"}).waitFor();
}

async function capture(page, folder, name) {
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
    "horizontal overflow at " + name);
  await page.screenshot({path:path.join(folder,name + ".png")});
}

async function main() {
  const [, , phase, origin, folder] = process.argv;
  const account = JSON.parse(await fs.readFile(path.join(folder,"reader.json"),"utf8"));
  const browser = await chromium.launch({channel:"chrome",headless:true});
  const screens = [
    {name:"desktop",viewport:{width:1360,height:900}},
    {name:"mobile",viewport:{width:390,height:844},isMobile:true,hasTouch:true},
  ];
  try {
    for (const {name,...viewport} of screens) {
      const state = path.join(folder,"reader-" + name + ".json");
      const context = await browser.newContext({...viewport,...(phase === "online" ? {} : {storageState:state})});
      const page = await context.newPage();
      page.setDefaultTimeout(75000);
      const errors = [];
      page.on("pageerror",error => errors.push(error.message));
      if (phase === "evaluation") {
        await page.goto(origin + "/?view=evolution");
        await page.getByRole("link",{name:"研究評估",exact:true}).waitFor();
        await page.getByRole("heading",{name:"研究評估",exact:true}).waitFor();
        assert.equal(await page.getByRole("heading",{name:"評估佇列"}).count(),0);
        assert.equal((await context.request.get(origin+"/api/h/research/rubric")).status(),403);
        await capture(page,folder,"evaluation-" + name);
        assert.deepEqual(errors,[]);
        await context.close();
        continue;
      }
      await page.goto(origin);
      if (phase === "online") {
        const registering = name === "desktop";
        await page.locator(registering ? "#human-sign-up" : "#human-sign-in").click();
        await capture(page,folder,(registering ? "register" : "login") + "-" + name);
        await page.locator("#human-username").fill(account.username);
        await page.locator("#human-password").fill(account.password);
        await page.locator("#human-submit").click();
        await page.locator("#human-sign-out").waitFor();
      }
      await page.getByRole("heading",{name:"研究總覽",exact:true}).waitFor();
      await page.locator("#cloud-status").filter({hasText: phase === "offline"
        ? /後端離線.*最後同步/ : /後端已連線/}).waitFor();
      await capture(page,folder,phase + "-overview-" + name);
      if (phase !== "offline") {
        await page.getByRole("link",{name:"個人科研空間"}).click();
        await page.getByRole("button",{name:"取得科研連線"}).waitFor();
        if (phase === "connect" && name === "desktop") await testConnection(context,page,origin);
        await capture(page,folder,phase + "-workspace-" + name);
        await context.storageState({path:state});
      } else {
        assert.equal(await page.locator("#human-workspace").isVisible(),false);
      }
      await page.goto(origin+"/?view=memory&solution=home-aloan&revision=1");
      await page.getByRole("heading",{name:/Home Aloan/i}).first().waitFor();
      await page.getByRole("heading",{name:"知識架構"}).waitFor();
      assert.equal(await page.locator(".m-piece").count(),13);
      await capture(page,folder,phase + "-knowledge-" + name);
      assert.deepEqual(errors,[]);
      await context.close();
    }
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
