const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const { chromium } = require(process.env.AQ_PLAYWRIGHT_MODULE || "playwright");

const folder = path.resolve(process.env.AQ_REVIEW_OUTPUT || path.resolve(__dirname, "../runs/scholar-architecture-goal"));
const entry = fs.readFileSync(path.join(folder, "review-url.txt"), "utf8").trim();
const revisionURL = new URL("/api/revision", entry);
const cards = "#library-results .research-card";
const sha = value => createHash("sha256").update(value).digest("hex");

function caseKey(link) {
  return new URL(link, entry).searchParams.get("case");
}

async function cardCases(page) {
  return page.locator(cards).evaluateAll(items => items.map(card => {
    const url = new URL(card.querySelector("a").href);
    return url.searchParams.get("case");
  }));
}

async function expectCards(page, expected) {
  await page.waitForFunction(({ selector, expectedCases }) => {
    const actual = [...document.querySelectorAll(selector)].map(card =>
      new URL(card.querySelector("a").href).searchParams.get("case"));
    return JSON.stringify(actual.slice().sort()) === JSON.stringify(expectedCases.slice().sort());
  }, { selector: cards, expectedCases: expected });
}

async function openLibrary(page) {
  const response = page.waitForResponse(response => response.url() === revisionURL.href && response.ok());
  await page.goto(entry);
  await page.locator("#research-library:not([hidden])").waitFor();
  return (await response).json();
}

async function openCase(page, link) {
  const response = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === "/api/revision" && caseKey(url) === caseKey(link) && response.ok();
  });
  await page.goto(link);
  await page.locator("#publication:not([hidden])").waitFor();
  await page.locator("#library-back").waitFor();
  return (await response).json();
}

async function inspectArtifact(page, artifact) {
  const card = page.locator(".artifact-item").filter({ hasText: artifact.title });
  const expectedURL = new URL("/api/artifact/" + artifact.id, entry).href;
  const preview = page.waitForResponse(response => response.url() === expectedURL && response.ok());
  await card.getByRole("button", { name: "預覽實際內容" }).click();
  assert.equal(sha(await (await preview).body()), artifact.sha256, "Private preview must retain the sealed bytes");
  assert.equal((await page.request.get(expectedURL)).status(), 403, "An anonymous request must not expose the attachment");
  const download = page.waitForEvent("download");
  await card.getByRole("link", { name: "下載實際檔案" }).click();
  assert.equal(sha(fs.readFileSync(await (await download).path())), artifact.sha256, "Downloaded bytes must match the SRP");
}

async function inspectStudy(page, link, metadata) {
  const view = await openCase(page, link);
  assert.equal(view.case, metadata.case);
  assert.equal(view.content.title, metadata.research.title);
  assert.equal(view.research, metadata.research.research_id);
  assert.equal(view.submission, metadata.research.revision_id);
  assert.equal(view.content.overview.positioning.primary_area, metadata.research.area);
  assert.deepEqual(view.content.contribution.secondary, metadata.research.secondary_tags);
  assert.equal(view.review, "pending_review");
  assert.equal(view.publication, "private");
  assert.equal(await page.locator("#paper > section[id^=chapter-]").count(), 8);
  assert.equal(metadata.research.review_status, view.review);
  assert.equal(metadata.research.evidence_count, Object.keys(view.evidence.evidence).length);
  assert.equal(metadata.research.artifact_count, view.artifacts.length);

  const cite = page.locator("#paper button.cite").first();
  await cite.click();
  const evidence = page.getByRole("dialog");
  await evidence.waitFor();
  assert.ok((await evidence.innerText()).trim().length > 20, "Evidence drawer must contain source content");
  await page.keyboard.press("Escape");
  assert.ok(await cite.evaluate(button => document.activeElement === button));
  for (const artifact of view.artifacts) await inspectArtifact(page, artifact);

  await page.getByRole("button", { name: "研究過程" }).click();
  await page.locator(".research-journal .journal-event").first().waitFor();
  const repairCount = view.timeline.filter(event => event.kind === "patch").length;
  assert.equal(await page.getByRole("heading", { name: "草稿局部修訂", exact: true }).count(), repairCount);
  await page.getByText("Prompt 與模型配置", { exact: true }).click();
  for (const [index, original] of view.inspector.rounds.entries()) {
    await page.locator("#prompt-round").selectOption(String(index));
    if (!original.redactions) assert.equal(sha(await page.locator("#prompt-effective").textContent()), original.sha256);
  }
  return { case: view.case, eight_chapters: true, artifact_count: view.artifacts.length,
    citation_accessible: true, timeline_events: view.timeline.length, repairs: repairCount, prompt_inspector: true };
}

async function exerciseFilters(page, studies) {
  const linked = studies.find(study => study.research.primary_tag && study.research.area);
  assert.ok(linked);
  const { area, primary_tag: tag, title } = linked.research;
  const areaControl = page.locator("#library-area");
  const tagControl = page.locator("#library-tag");
  const statusControl = page.locator("#library-status");
  const query = page.locator("#library-query");
  const getCases = subset => subset.map(study => study.case);
  const asTag = study => [study.research.primary_tag, ...(study.research.secondary_tags || [])].includes(tag);

  await areaControl.selectOption(area);
  await expectCards(page, getCases(studies.filter(study => study.research.area === area)));
  await areaControl.selectOption("");
  await tagControl.selectOption(tag);
  await expectCards(page, getCases(studies.filter(asTag)));
  await tagControl.selectOption("");
  await statusControl.selectOption("pending_review");
  await expectCards(page, getCases(studies.filter(study => study.research.review_status === "pending_review")));
  await statusControl.selectOption("");

  await areaControl.selectOption(area);
  await tagControl.selectOption(tag);
  await statusControl.selectOption("pending_review");
  await query.fill(title);
  await expectCards(page, [linked.case]);
  const selectedCard = page.locator(cards).getByRole("link", { name: title, exact: true });
  await selectedCard.click();
  await page.locator("#publication:not([hidden])").waitFor();
  await page.locator("#library-back").click();
  await page.locator("#research-library:not([hidden])").waitFor();
  await expectCards(page, [linked.case]);
  assert.equal(await query.inputValue(), title);
  assert.equal(await areaControl.inputValue(), area);
  assert.equal(await tagControl.inputValue(), tag);
  assert.equal(await statusControl.inputValue(), "pending_review");

  await query.fill("沒有任何一份資料的測試字串-17394");
  await expectCards(page, []);
  await page.locator("#library-reset").click();
  await expectCards(page, getCases(studies));
  for (const control of [query, areaControl, tagControl, statusControl]) assert.equal(await control.inputValue(), "");
}

async function checkOverflow(page) {
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "Page must fit the viewport");
}

async function verify() {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.AQ_BROWSER || undefined });
  try {
    const desktop = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const errors = [];
    for (const page of [desktop, mobile]) page.on("pageerror", error => errors.push(error.message));

    assert.equal((await desktop.request.get(revisionURL.href)).status(), 403);
    assert.equal((await desktop.request.get(revisionURL.href, { headers: { Authorization: "Bearer wrong" } })).status(), 403);
    assert.equal((await desktop.request.get(new URL("/api/revision?case=01-objective", entry).href)).status(), 403);
    const library = await openLibrary(desktop);
    const studies = library.studies.filter(study => study.research);
    assert.equal(studies.length, 8, "Expected eight real sealed studies");
    await expectCards(desktop, studies.map(study => study.case));
    assert.equal(new Set(await cardCases(desktop)).size, 8);
    assert.equal(await desktop.locator("#publication").isVisible(), false);
    await checkOverflow(desktop);
    const links = await desktop.locator(cards + " a").evaluateAll(items => items.map(link => link.href));
    assert.equal(links.length, 8, "Each research card has one reading entry");
    for (const study of studies) {
      const card = desktop.locator(cards).filter({ has: desktop.getByRole("link", { name: study.research.title, exact: true }) });
      assert.equal(await card.count(), 1);
      const text = await card.innerText();
      assert.ok(text.includes(study.research.primary_tag), "Published contribution tag must be on the card");
      assert.match(text, /待科學審查/);
      assert.doesNotMatch(text, /\btoken\b|事件\s*\d+|科學審查通過|評分[\s：:]*\d/i);
    }
    await desktop.screenshot({ path: path.join(folder, "research-library-desktop.png") });
    await exerciseFilters(desktop, studies);

    const details = [];
    for (const link of links) {
      details.push(await inspectStudy(desktop, link, studies.find(study => study.case === caseKey(link))));
    }
    assert.ok(details.some(item => item.repairs > 0));
    assert.ok(details.some(item => item.artifact_count > 0));
    await openLibrary(mobile);
    await expectCards(mobile, studies.map(study => study.case));
    await checkOverflow(mobile);
    await mobile.screenshot({ path: path.join(folder, "research-library-mobile.png") });
    for (const link of links) {
      await openCase(mobile, link);
      await checkOverflow(mobile);
    }
    assert.deepEqual(errors, []);

    const result = {
      pass: true, cards: 8, desktop: [1440, 1000], mobile: [390, 844],
      filters: ["keyword", "research_area", "contribution_tag", "review_status", "combined", "empty", "reset"],
      restored_filters: true, anonymous_library_and_detail: 403, details
    };
    fs.writeFileSync(path.join(folder, "library-browser-verification.json"), JSON.stringify(result, null, 2) + "\n");
    console.log(JSON.stringify(result));
  } finally {
    await browser.close();
  }
}

verify().catch(error => {
  console.error(String(error).replace(/#[A-Za-z0-9_-]{32}/g, "#[redacted]"));
  process.exitCode = 1;
});
