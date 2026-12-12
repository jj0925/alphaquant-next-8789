"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const {randomBytes} = require("node:crypto");
const {chromium} = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const [, , address, output, mode, reader] = process.argv;
  const origin = new URL(address).origin;
  await fs.mkdir(output, {recursive:true});
  const browser = await chromium.launch({channel:"chrome", headless:true});
  try {
    const desktop = await browser.newPage({viewport:{width:1320,height:950}});
    const errors = [];
    let session;
    if (mode === "create") {
      const creds = {username:"browser-"+randomBytes(6).toString("hex"), password:randomBytes(18).toString("hex")};
      const enrollment = await desktop.request.post(origin+"/api/h/register", {data:creds,headers:{"Origin":origin}});
      assert.equal(enrollment.status(),201);
      session = (await enrollment.json()).session;
    } else if (mode === "record" || mode === "admitted") {
      session = JSON.parse(await fs.readFile(reader,"utf8")).human_session;
    }
    if (session) await desktop.addInitScript(token => localStorage.setItem("alphaquant-h-session",token),session);
    desktop.on("pageerror", error => errors.push(error.message));
    await desktop.goto(origin + "/?view=memory&solution=home-aloan&revision=1");
    const demo = desktop.getByRole("region", {name:"AI 示範研究母版"});
    await demo.getByText("0.796470", {exact:true}).waitFor();
    await demo.getByText("0.799340", {exact:true}).waitFor();
    await demo.getByText("0.800331", {exact:true}).waitFor();
    await demo.getByText("查看十三塊拼圖的實作與證據").click();
    assert.equal(await demo.locator(".demo-piece").count(), 13);
    await demo.locator(".demo-head").scrollIntoViewIfNeeded();
    await desktop.screenshot({path:path.join(output,"mother-desktop.png")});
    const mobile = await browser.newPage({viewport:{width:400,height:900},isMobile:true,deviceScaleFactor:1,hasTouch:true});
    if (session) await mobile.addInitScript(token => localStorage.setItem("alphaquant-h-session",token),session);
    await mobile.goto(origin + "/?view=memory&solution=home-aloan&revision=1");
    const mobileDemo = mobile.getByRole("region", {name:"AI 示範研究母版"});
    await mobileDemo.getByText("0.796470", {exact:true}).waitFor();
    await mobileDemo.locator(".demo-head").scrollIntoViewIfNeeded();
    assert.ok(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await mobile.screenshot({path:path.join(output,"mother-mobile.png")});
    if (mode === "create") {
      await desktop.goto(origin+"/");
      const connections = desktop.getByText("Agent 科研連線",{exact:true});
      await connections.click();
      await desktop.getByPlaceholder("例如  還款行為重現").fill("瀏覽器連線驗收");
      await desktop.getByRole("button",{name:"產生連線"}).click();
      const input = desktop.getByRole("textbox",{name:"Agent 邀請連結"});
      await input.waitFor();
      const invite = new URL(await input.inputValue());
      const endpoint = invite.origin+invite.pathname;
      const discovery = await desktop.request.get(endpoint,{headers:{Authorization:"Bearer "+invite.hash.slice(1)}});
      assert.equal(discovery.status(),200);
      assert.equal((await discovery.json()).format,"alphaquant.scholar.exchange.v1");
      desktop.once("dialog", dialog => dialog.accept());
      await desktop.getByRole("button",{name:"撤銷",exact:true}).click();
      await desktop.getByText("已撤銷連線。",{exact:true}).waitFor();
      const revoked = await desktop.request.get(endpoint,{headers:{Authorization:"Bearer "+invite.hash.slice(1)}});
      assert.equal(revoked.status(),403);
      await desktop.reload();
      await desktop.getByText("Agent 科研連線",{exact:true}).click();
      await desktop.screenshot({path:path.join(output,"agent-connections.png")});
      await desktop.goto(origin+"/?view=evolution");
      await desktop.getByText("閱讀評分規則",{exact:true}).click();
      await desktop.getByText("資料、切分與來源可追溯",{exact:true}).click();
      await desktop.locator("#external-queue").scrollIntoViewIfNeeded();
      await desktop.screenshot({path:path.join(output,"review-rules.png")});
    }
    if (mode === "record") {
      await desktop.goto(origin+"/?view=evolution#external-queue");
      await desktop.locator("#external-queue .exchange-summary").first().click();
      await desktop.getByText("獨立評估",{exact:true}).waitFor();
      await desktop.locator("#external-queue").scrollIntoViewIfNeeded();
      await desktop.screenshot({path:path.join(output,"luna-sol-review.png")});
    }
    if (mode === "admitted") {
      const accepted = desktop.getByText("經獨立評估及人工准入的研究知識",{exact:true});
      await accepted.waitFor();
      assert.equal(await accepted.locator("..").locator(".demo-piece").count(),2);
      await accepted.scrollIntoViewIfNeeded();
      await desktop.screenshot({path:path.join(output,"luna-approved-knowledge.png")});
      await desktop.goto(origin+"/");
      await desktop.getByText("已准入研究",{exact:true}).waitFor();
    }
    assert.deepEqual(errors,[]);
    process.stdout.write("Browser checks passed on desktop and mobile.\n");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode=1; });
