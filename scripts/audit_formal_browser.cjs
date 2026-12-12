"use strict";
const assert = require("node:assert/strict");
const {randomBytes} = require("node:crypto");
const fs = require("node:fs/promises");
const path = require("node:path");
const {chromium} = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const [, , receiptPath, output, liveOrigin] = process.argv;
  const fixture = JSON.parse(await fs.readFile(receiptPath,"utf8"));
  const origin = fixture.origin;
  await fs.mkdir(output,{recursive:true});
  const browser = await chromium.launch({channel:"chrome",headless:true});
  const errors = [];
  const options = [{name:"desktop", viewport:{width:1360,height:960}},
                   {name:"mobile", viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1}];
  const shot = async (page, view, name) => {
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth+1),view+" overflows");
    await page.screenshot({path:path.join(output,view+"-"+name+".png"),fullPage:false});
  };
  const login = async (page, role) => {
    await page.goto(origin);
    await page.locator("#human-sign-in").click();
    await page.locator("#human-username").fill("audit-"+role);
    await page.locator("#human-password").fill("Example-local-audit-"+role+"-only123");
    await page.locator("#human-submit").click();
    await page.getByRole("link",{name:"個人科研空間"}).waitFor();
  };
  try {
    if (liveOrigin) {
      const page=await browser.newPage({viewport:options[0].viewport});
      await page.goto(liveOrigin);
      await page.getByRole("heading",{name:"AlphaQuant 研究空間"}).waitFor();
      await shot(page,"live-entry","desktop");
      await page.close();
    }
    for (const settings of options) {
      const {name,...device}=settings;
      const visitor=await browser.newPage(device);
      visitor.on("pageerror",e=>errors.push(e.message));
      await visitor.goto(origin);
      await visitor.locator("#human-sign-up").click();
      await visitor.getByRole("heading",{name:"註冊帳號"}).waitFor();
      await shot(visitor,"register",name);
      await visitor.locator("#human-username").fill("visual-"+randomBytes(4).toString("hex"));
      await visitor.locator("#human-password").fill("Fixture-registration-long-123456");
      await visitor.locator("#human-submit").click();
      await visitor.getByRole("heading",{name:"研究總覽",exact:true}).waitFor();
      assert.equal(await visitor.evaluate(()=>localStorage.getItem("alphaquant-h-session")),null);
      assert.ok((await visitor.context().cookies()).find(c=>c.name==="alphaquant_h" && c.httpOnly));
      await visitor.close();

      const context=await browser.newContext(device);
      const reader=await context.newPage();
      reader.on("pageerror",e=>errors.push(e.message));
      await login(reader,"reader");
      await reader.getByRole("heading",{name:"已發表研究",exact:true}).waitFor();
      assert.equal(await reader.getByText("Agent 科研連線",{exact:true}).count(),0);
      await shot(reader,"library",name);
      await reader.getByRole("link",{name:/融合重現與配對比較/}).click();
      await reader.getByRole("heading",{name:"融合重現與配對比較"}).waitFor();
      await reader.getByText("獨立評估",{exact:true}).scrollIntoViewIfNeeded();
      assert.equal(await reader.locator("meter").count(),3);
      await shot(reader,"published-evaluation",name);
      await reader.goto(origin+"/?view=memory&solution=home-aloan&revision=1");
      const demo=reader.getByRole("region",{name:"AI 示範研究母版"});
      await demo.getByText("0.796470",{exact:true}).scrollIntoViewIfNeeded();
      await shot(reader,"memory",name);
      await reader.getByRole("link",{name:"個人科研空間"}).click();
      await reader.getByRole("heading",{name:"個人科研空間"}).waitFor();
      assert.equal(await reader.getByLabel("研究方向（選填）").isVisible(),false);
      await shot(reader,"workspace",name);
      await reader.getByRole("button",{name:"取得科研連線"}).click();
      const field=reader.getByRole("textbox",{name:"Agent 科研連結"});
      await field.waitFor();
      assert.ok((await field.inputValue()).startsWith("https://scholar.example.test/api/s/connect#"));
      const row=reader.getByRole("heading",{name:"我的授權"}).locator("..");
      await row.getByText("自主科研",{exact:true}).first().waitFor();
      reader.once("dialog",dialog=>dialog.accept());
      await row.getByRole("button",{name:"撤銷"}).first().click();
      await row.getByText("已撤銷",{exact:true}).first().waitFor();
      await reader.reload();
      await reader.getByRole("heading",{name:"個人科研空間"}).waitFor();
      const another=await reader.context().newPage();
      await another.goto(origin+"/?view=memory");
      await another.getByRole("heading",{name:"研究知識庫"}).waitFor();
      await reader.locator("#human-sign-out").click();
      await another.getByRole("heading",{name:"AlphaQuant 研究空間"}).waitFor();
      await context.close();

      const admin=await browser.newPage(device);
      admin.on("pageerror",e=>errors.push(e.message));
      await login(admin,"admin");
      await admin.getByRole("link",{name:/評估佇列/}).click();
      await admin.getByRole("heading",{name:"評估佇列",exact:true}).waitFor();
      await admin.getByText("閱讀評分規則",{exact:true}).click();
      await admin.getByText("資料、切分與來源可追溯",{exact:true}).click();
      await shot(admin,"queue",name);
      await admin.getByRole("link",{name:/垃圾桶/}).click();
      await admin.getByRole("heading",{name:"垃圾桶",exact:true}).waitFor();
      await admin.getByText("補充比較的退回紀錄",{exact:true}).waitFor();
      await shot(admin,"trash",name);
      await admin.goto(origin+"/?case=02-data");
      await admin.getByRole("heading",{name:"找不到研究"}).waitFor();
      await admin.close();
    }
    assert.deepEqual(errors,[]);
    console.log("Browser UI, same-account tabs, register, login, publication, grant and revoke verified at desktop and mobile widths.");
  } finally {
    await browser.close();
  }
}

main().catch(error=>{console.error(error);process.exitCode=1;});
