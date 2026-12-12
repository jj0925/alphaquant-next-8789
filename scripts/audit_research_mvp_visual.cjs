"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createHash } = require("node:crypto");

const tools = path.resolve(process.env.AQ_VISUAL_MODULES || "node_modules");
const { chromium } = require(path.join(tools, "playwright"));
const { PNG } = require(path.join(tools, "pngjs"));
const pixelmatch = require(path.join(tools, "pixelmatch")).default;
const devices = [
  { name: "desktop", viewport: { width: 1360, height: 960 } },
  { name: "mobile", viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
];
const title = "融合重現與配對比較";

async function visible(locator) {
  await locator.first().waitFor({ state: "visible" });
}

async function head(page, name) {
  await visible(page.getByRole("heading", { name, exact: true }));
}

async function signIn(page, origin, role) {
  await page.goto(origin);
  await page.locator("#human-sign-in").click();
  await page.locator("#human-username").fill("audit-" + role);
  await page.locator("#human-password").fill("Example-local-audit-" + role + "-only123");
  await page.locator("#human-submit").click();
  await visible(page.getByRole("link", { name: "個人科研空間" }));
}

function selectTab(page, name) {
  return page.getByRole("navigation", { name: "論文分類導覽" }).getByRole("button", { name, exact: true }).click();
}

async function main() {
  const [fixtureFile, output, baseline] = process.argv.slice(2);
  assert.ok(fixtureFile && output && baseline, "Pass fixture receipt, new output directory and baseline, or '-' for first capture.");
  const { origin, published, marker } = JSON.parse(await fs.readFile(fixtureFile, "utf8"));
  const site = new URL(origin);
  assert.equal(site.hostname, "127.0.0.1");
  assert.ok(site.port && !["8769", "8771"].includes(site.port));
  assert.equal(marker, "aq-mvp-synthetic-browser");
  if (baseline !== "-") assert.notEqual(path.resolve(output), path.resolve(baseline));
  await fs.mkdir(output);
  const browser = await chromium.launch({
    executablePath: process.env.AQ_VISUAL_CHROME, headless: true,
    args: ["--disable-lcd-text", "--font-render-hinting=none", "--force-color-profile=srgb"],
  });
  const environment = {
    browser: browser.version(),
    playwright: require(path.join(tools, "playwright/package.json")).version,
    pngjs: require(path.join(tools, "pngjs/package.json")).version,
    pixelmatch: require(path.join(tools, "pixelmatch/package.json")).version,
    platform: process.platform, locale: "zh-TW", timezone: "Asia/Taipei", devices,
  };
  const formats = [];
  const errors = [];
  const steps = [];
  const expected = baseline === "-" ? null : JSON.parse(await fs.readFile(path.join(baseline, "receipt.json"), "utf8"));
  if (expected) assert.deepEqual(environment, expected.environment, "Browser profile differs from the frozen baseline.");
  async function shot(page, device, name) {
    await page.evaluate(async () => { await document.fonts.ready; });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), name + " horizontal overflow");
    const basename = device + "-" + name + ".png";
    const screenshot = await page.screenshot({
      path: path.join(output, basename), fullPage: true, animations: "disabled", caret: "hide",
      mask: [page.getByText(/^有效期限 \d/), page.getByText(/^建立 \d/)],
    });
    formats.push({ file: basename, sha256: createHash("sha256").update(screenshot).digest("hex") });
  }

  try {
    for (const { name, ...device } of devices) {
      const profile = {
        ...device, locale: "zh-TW", timezoneId: "Asia/Taipei",
        deviceScaleFactor: 1, colorScheme: "light", reducedMotion: "reduce",
      };
      const ctx = await browser.newContext(profile);
      await ctx.route("**/*", route => {
        const url = new URL(route.request().url());
        return url.origin === origin || url.protocol === "blob:" ? route.continue() : route.abort();
      });
      const page = await ctx.newPage();
      page.on("pageerror", error => errors.push(error.message));
      page.setDefaultTimeout(9000);
      const save = state => shot(page, name, state);
      await page.goto(origin);
      await head(page, "AlphaQuant 研究空間");
      await save("signed-out");
      await page.locator("#human-sign-in").click();
      await head(page, "登入研究空間");
      await save("login");
      await page.locator("#human-close").click();
      await page.locator("#human-sign-up").click();
      await head(page, "註冊帳號");
      await save("registration");
      await page.locator("#human-close").click();

      await signIn(page, origin, "reader");
      await head(page, "已發表研究");
      const search = page.getByRole("searchbox");
      await search.fill("沒有符合的合成標題");
      await visible(page.getByText("目前沒有符合條件的研究。", { exact: true }));
      await save("overview-no-results");
      await search.fill("");
      await page.locator(".formal-shelf label").filter({ hasText: /^研究領域/ }).locator("select").selectOption("evaluation_validation");
      const paper = page.getByRole("link", { name: new RegExp(title) }).first();
      await visible(paper);
      await save("overview");
      await paper.click();
      await head(page, title);
      await visible(page.locator(".h-paper-outline a"));
      assert.equal(await page.locator(".h-paper-content h2").count(), 8);
      await save("paper");
      await selectTab(page, "科研材料");
      await head(page, "科研產物");
      const card = page.locator(".h-material-card").filter({ hasText: "sample.py" });
      await card.getByRole("button", { name: "預覽" }).click();
      await visible(card.getByText("print('formal access fixture')"));
      const download = await Promise.all([
        page.waitForEvent("download"),
        card.getByRole("link", { name: "下載原檔" }).click(),
      ]);
      assert.equal(download[0].suggestedFilename(), "sample.py");
      assert.equal(await page.locator(".h-material-card").filter({ hasText: "sample.csv" }).getByRole("link", { name: "下載原檔" }).count(), 0);
      await save("materials-preview");
      await selectTab(page, "知識關聯");
      await head(page, "知識拼圖的沿用與改動");
      await visible(page.getByText(/P10/));
      await save("knowledge");
      await selectTab(page, "研究歷程");
      await head(page, "平台實際留存的科研歷程");
      await save("timeline");
      await selectTab(page, "獨立評估");
      await head(page, "人類治理");
      await visible(page.getByText("程式核驗及涵蓋範圍", { exact: true }));
      await page.getByText("程式核驗及涵蓋範圍", { exact: true }).click();
      for (const summary of await page.locator(".exchange-evaluation summary").filter({ hasText: /^查看 .* 的理由與判準$/ }).all()) {
        await summary.click();
      }
      await visible(page.getByRole("heading", { name: "資料、切分與來源可追溯", exact: true }));
      await save("evaluation");
      const citation = page.locator(".exchange-evaluation .h-citation").first();
      await citation.click();
      await visible(page.locator("dialog[open]"));
      await save("evidence");
      await page.locator("#close-evidence").click();
      await page.locator("dialog[open]").waitFor({ state: "hidden" });
      await page.goto(origin + "/?view=evolution");
      await head(page, "研究評估");
      assert.equal(await page.getByRole("heading", { name: "評估佇列", exact: true }).count(), 0);
      await save("reader-evaluations");
      await page.goto(origin + "/?view=memory");
      await head(page, "研究知識庫");
      await visible(page.getByRole("link", { name: /Home Aloan/ }));
      await save("memory");
      await page.getByRole("link", { name: /Home Aloan/ }).first().click();
      await head(page, "知識架構");
      assert.equal(await page.locator(".m-piece").count(), 13);
      await visible(page.getByRole("region", { name: "AI 示範研究母版" }));
      await save("memory-architecture");
      await page.locator(".m-piece").filter({ hasText: "P02" }).first().click();
      await visible(page.getByRole("navigation", { name: "研究知識路徑" }));
      await save("memory-piece");

      await page.locator("#human-sign-out").click();
      await head(page, "AlphaQuant 研究空間");
      await signIn(page, origin, "author");
      await page.getByRole("link", { name: "個人科研空間" }).click();
      await head(page, "我的授權");
      await save("workspace");
      await page.getByRole("button", { name: "取得科研連線", exact: true }).click();
      const invitation = page.getByRole("textbox", { name: "Agent 科研連結" });
      await visible(invitation);
      assert.match(await invitation.inputValue(), /^https:\/\/scholar\.example\.test\/api\/s\/connect#/);
      await page.reload();
      const grant = page.locator("details.h-grant").filter({ hasText: "自主科研" }).first();
      await grant.locator("summary").first().click();
      await visible(grant.getByRole("button", { name: "撤銷", exact: true }));
      await save("workspace-grant");
      page.once("dialog", dialog => dialog.accept());
      await grant.getByRole("button", { name: "撤銷", exact: true }).click();
      await visible(grant.getByText("已撤銷", { exact: true }));
      await save("workspace-revoked");
      if (!(await grant.evaluate(node => node.open))) await grant.locator("summary").first().click();
      await visible(grant.getByRole("button", { name: "從清單移除", exact: true }));
      page.once("dialog", dialog => dialog.accept());
      await grant.getByRole("button", { name: "從清單移除", exact: true }).click();
      await grant.waitFor({ state: "detached" });
      await page.locator("#human-sign-out").click();
      await head(page, "AlphaQuant 研究空間");

      await signIn(page, origin, "admin");
      await page.goto(origin + "/?view=evolution");
      await head(page, "評估佇列");
      await visible(page.getByRole("link", { name: /等待評估的配對實驗/ }));
      await page.getByText("閱讀評分規則", { exact: true }).click();
      await save("admin-queue");
      await page.goto(origin + "/?view=trash");
      await head(page, "垃圾桶");
      await visible(page.getByText("補充比較的退回紀錄", { exact: true }));
      await save("admin-trash");
      const direct = await page.request.get(origin + "/api/h/research/record?id=" + published);
      assert.equal(direct.status(), 200);
      steps.push(name + ": signed-out, login/register forms, search, all paper tabs, download/preview, evidence, M, grant create/revoke/hide, queue/trash");
      await ctx.close();
    }
    assert.deepEqual(errors, []);
    const differences = [];
    if (expected) {
      assert.deepEqual(formats.map(item => item.file), expected.images.map(item => item.file), "Frozen image inventory differs.");
      for (const { file } of formats) {
        const reference = await fs.readFile(path.join(baseline, file));
        assert.equal(createHash("sha256").update(reference).digest("hex"),
          expected.images.find(item => item.file === file).sha256, "Baseline file was altered: " + file);
        const old = PNG.sync.read(reference);
        const current = PNG.sync.read(await fs.readFile(path.join(output, file)));
        if (old.width !== current.width || old.height !== current.height) {
          differences.push({ file, expected: [old.width, old.height], actual: [current.width, current.height] });
          continue;
        }
        const diff = new PNG({ width: old.width, height: old.height });
        const changed = pixelmatch(old.data, current.data, diff.data, old.width, old.height, { threshold: 0, includeAA: true });
        if (changed !== 0) {
          differences.push({ file, changed });
          await fs.writeFile(path.join(output, "diff-" + file), PNG.sync.write(diff));
        }
      }
    }
    const receipt = { environment, steps, images: formats, differences };
    await fs.writeFile(path.join(output, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n");
    assert.deepEqual(differences, [], "Visual regression detected. Account and grant timestamps alone are masked.");
    console.log(JSON.stringify({ images: formats.length, matched: expected ? formats.length : 0, checks: steps }));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
