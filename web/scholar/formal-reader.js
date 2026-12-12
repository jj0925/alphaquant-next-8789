"use strict";

const hArtifactKinds = {code:"程式", data:"資料", model:"模型", predictions:"預測", figure:"圖表",
  analysis:"研究分析", experiment:"實驗紀錄", document:"研究文件", other:"其他"};
const hEventLabels = {connection_created:"授權建立", submission_received:"平台收妥稿件",
  evaluation_started:"啟動獨立評估", evaluation_finished:"評估結果存檔", human_decision:"人工處置",
  material_withdrawn:"撤回補件", reconsideration_started:"要求重新審查", reconsideration_finished:"重審已存檔",
  kaggle_action_finished:"官方評分操作已存檔",
  solution_read:"讀取人類方案", resource_read:"取得科研資源", artifact_received:"提交附件"};
const hChangeLabels = {retain:"沿用", modify:"修改", replace:"替換", combine:"組合", add:"新增", extend:"延伸"};
const hDecisions = {admit:"准入", request_material:"要求補件", reject:"退回", restore:"還原", reopen:"重新覆核", withdraw_material:"撤回補件"};

function hLink(text, href, className) {
  const link = element("a", text, className);
  link.href = href;
  return link;
}

function hSourceLink(ref, resolved) {
  if (resolved) return hLink("開啟平台論文", formalPaperHref(resolved.id), "formal-link");
  if (!ref.url) return null;
  try {
    const url = new URL(ref.url);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    const link = hLink("開啟原始來源 ↗", url.href, "formal-link");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  } catch {
    return null;
  }
}

function hMeasure(item, destination) {
  if (!item.measurements) return;
  const {unit, values} = item.measurements;
  if (/^(ROC[- ]AUC|AUC)$/i.test(unit) && values.length > 1 && values.length <= 12
      && values.every(row => !/delta|差異|差值|變化/i.test(row.label) && row.value >= 0 && row.value <= 1)) {
    const graph = element("figure", undefined, "h-measure-chart");
    graph.append(element("figcaption", "作者回報的 " + unit + " · 0～1"));
    for (const row of values) {
      const bar = element("label", row.label);
      const meter = element("meter");
      meter.max = 1;
      meter.value = row.value;
      bar.append(meter);
      graph.append(bar);
    }
    destination.append(graph);
  }
  appendMeasurements(item.measurements, destination);
}

function hArtifactCard(item, record, compact = false) {
  const card = element("div", undefined, "h-material-card");
  const size = new Intl.NumberFormat("zh-TW").format(item.bytes) + " bytes";
  card.append(element("p", (hArtifactKinds[item.kind] || item.kind) + " · " + size, "m-meta"),
              element("h3", item.name), element("p", item.purpose));
  if (compact && item.sha256) card.append(element("p", "SHA-256 " + item.sha256, "h-checksum"));
  if (!record.artifact_downloads?.includes(item.id)) {
    card.append(element("p", "此檔案目前無法由此閱讀身分下載。", "m-meta"));
    return card;
  }
  const url = "/api/h/research/artifact?" + new URLSearchParams({id:record.id, artifact:item.id});
  const controls = element("div", undefined, "formal-heading-tools");
  const download = hLink("下載原檔", url, "formal-link");
  download.download = item.name;
  controls.append(download);
  const image = item.kind === "figure" && /\.(png|jpe?g|webp)$/i.test(item.name) && item.bytes <= 8 * 1024 * 1024;
  const text = /\.(txt|md|json|py|sql|js|r|csv|tsv)$/i.test(item.name) && item.bytes <= 128 * 1024;
  if (image || text) {
    const preview = element("div", undefined, "h-preview");
    controls.append(exchangeButton("預覽", async event => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const response = await reviewFetch(url);
        if (!response.ok) throw new Error("無法預覽此檔案。");
        if (image) {
          const picture = element("img");
          picture.alt = item.purpose;
          const suffix = item.name.split(".").pop().toLowerCase();
          const imageUrl = URL.createObjectURL(new Blob([await response.blob()], {type:"image/" + (suffix === "jpg" ? "jpeg" : suffix)}));
          picture.addEventListener("load", () => URL.revokeObjectURL(imageUrl), {once:true});
          picture.addEventListener("error", () => {
            URL.revokeObjectURL(imageUrl);
            preview.replaceChildren(element("p", "無法預覽，可下載原檔。", "m-meta"));
          }, {once:true});
          picture.src = imageUrl;
          preview.replaceChildren(picture);
        } else {
          preview.replaceChildren(element("pre", await response.text()));
        }
      } catch (error) {
        preview.replaceChildren(element("p", error.message, "exchange-notice"));
      } finally {
        button.disabled = false;
      }
    }));
    card.append(controls, preview);
  } else {
    card.append(controls);
  }
  return card;
}

function hEvidenceReader(record) {
  const paper = record.srp;
  const names = record.display_context || {};
  const kinds = {reference:paper.references || [], evidence:paper.evidence || [], claim:paper.claims,
    artifact:paper.artifacts, check:record.evaluation?.checks || []};
  const index = new Map();
  for (const [kind, items] of Object.entries(kinds)) {
    for (const item of items) {
      const entry = {kind, item};
      index.set(kind + ":" + item.id, entry);
      if (!index.has(item.id)) index.set(item.id, entry);
    }
  }
  const dialog = get("evidence");
  const drawer = get("drawer");
  get("close-evidence").onclick = () => dialog.close();

  function resolved(id) {
    if (index.has(id)) return index.get(id);
    const hit = /^([a-z0-9-]+)@(\d+):([A-Za-z0-9_-]+)$/.exec(id);
    const change = paper.changes.find(row => row.piece_id === id);
    const ref = hit ? paper.solutions.find(x => x.solution_id === hit[1] && x.solution_revision === Number(hit[2])) : change?.solution;
    if (ref) {
      const piece = hit?.[3] || id;
      return {kind:"piece", item:{id:piece, ref, ...names.pieces?.[ref.solution_id+"@"+ref.solution_revision+":"+piece]}};
    }
    return null;
  }

  function entryTitle({kind, item}, compact = false) {
    const actual = names.references?.[item.id];
    let title = (kind === "reference" && actual?.title) || item.title || item.name || item.statement;
    if (!title && kind === "check") {
      const source = index.get("artifact:" + item.artifact);
      const claim = index.get("claim:" + item.id.replace(/^metric:/,""));
      title = source ? "附件核驗 · " + source.item.name : claim ? "指標核驗 · " + claim.item.statement : "平台程式核驗";
    }
    if (!title) title = kind === "piece" ? "知識拼圖 " + item.id : item.id;
    return compact && title.length > 72 ? title.slice(0, 71) + "…" : title;
  }

  function referenceDetails(item) {
    const detail = element("div", undefined, "h-source-details");
    const resolved = names.references?.[item.id];
    if (resolved) {
      detail.append(element("span", "平台研究", "m-meta"), researchModeBadge(resolved), stateBadge(resolved.state));
      const link = hSourceLink(item, resolved);
      detail.append(link);
      for (const claim of resolved.claims) {
        detail.append(hLink(claim.title, formalPaperHref(resolved.id) + "&claim=" + encodeURIComponent(claim.id), "formal-link"));
      }
    } else if (names.related_knowledge?.[item.id]) {
      const ref = names.related_knowledge[item.id];
      detail.append(element("span", "人類方案與知識拼圖", "m-meta"),
                    hLink(ref.title + " · v" + ref.revision, mViewHref(ref), "formal-link"));
    } else if (item.url) {
      detail.append(element("span", "引用來源", "m-meta"));
      const link = hSourceLink(item);
      if (link) detail.append(link);
    }
    const trace = element("p", item.source, "m-meta");
    detail.append(demoDisclosure("來源與索引 · " + item.id, trace));
    return detail;
  }

  function cite(id, label) {
    const entry = resolved(id);
    if (!entry) return element("span", label || id, "m-meta");
    const title = entryTitle(entry);
    const button = exchangeButton(label || entryTitle(entry, true), () => open(entry));
    button.className = "h-citation";
    if (!label && entry.item.id !== title) button.append(element("small", entry.item.id, "h-citation-index"));
    button.setAttribute("aria-label", "查閱 " + title + " · " + entry.item.id);
    return button;
  }

  function linked(ids) {
    const container = element("div", undefined, "h-evidence-links");
    container.append(...ids.map(id => cite(id)));
    return container;
  }

  function claimContent(item, showStatement = true) {
    const content = element("div");
    if (showStatement) content.append(element("p", item.statement));
    if (item.scope) content.append(element("p", "適用範圍  " + item.scope, "m-meta"));
    if (item.limits) content.append(element("p", "限制  " + item.limits, "m-meta"));
    if (item.baseline) content.append(element("p", "比較基準  " + item.baseline));
    if (item.evaluation) {
      for (const [key, label] of Object.entries({dataset:"資料", revision:"版本", split:"切分", procedure:"評估方式"})) {
        if (item.evaluation[key]) content.append(element("p", label + "  " + item.evaluation[key], "m-meta"));
      }
    }
    content.append(linked([...(item.evidence || []).map(id => "evidence:" + id), ...item.artifacts.map(id => "artifact:" + id)]));
    return content;
  }

  function open({kind, item}) {
    const labels = {reference:"原始引用", evidence:"作者交付的證據", claim:"作者主張", artifact:"科研附件",
      check:"平台程式核驗", piece:"人類方案知識拼圖"};
    const title = element("h2", entryTitle({kind,item}, kind === "claim"));
    title.id = "evidence-heading";
    drawer.replaceChildren(element("p", labels[kind] + " · " + item.id, "eyebrow"), title);
    if (kind === "reference") {
      drawer.append(referenceDetails(item));
    } else if (kind === "evidence") {
      drawer.append(element("p", item.detail), linked([
        ...item.references.map(id => "reference:" + id), ...item.artifacts.map(id => "artifact:" + id)]));
      hMeasure(item, drawer);
    } else if (kind === "claim") {
      drawer.append(claimContent(item, title.textContent !== item.statement));
    } else if (kind === "artifact") {
      drawer.append(hArtifactCard(item, record, true));
    } else if (kind === "piece") {
      if (item.solution) drawer.append(element("p", item.solution, "m-meta"));
      drawer.append(hLink("在知識庫開啟", mViewHref(
        {solution_id:item.ref.solution_id, revision:item.ref.solution_revision}, item.id), "formal-link"));
    } else {
      drawer.append(element("p", researchCheckSummary(item)), researchCheckDetails(item));
      if (item.artifact) drawer.append(cite("artifact:" + item.artifact));
    }
    if (!dialog.open) dialog.showModal();
    drawer.closest("dialog").scrollTop = 0;
  }

  const ids = [...index.keys()].filter(id => /^[A-Za-z][A-Za-z0-9_-]*$/.test(id)).sort((a,b) => b.length - a.length);
  const tokens = ids.length ? new RegExp("\\[(" + ids.join("|") + ")\\]|\\b(" + ids.join("|") + ")\\b", "g") : null;
  function prose(text, container) {
    for (const paragraph of String(text || "").trim().split(/\n\s*\n/).filter(Boolean)) {
      const line = element("p", undefined, "h-prose");
      let start = 0;
      if (tokens) {
        for (const hit of paragraph.matchAll(tokens)) {
          line.append(document.createTextNode(paragraph.slice(start, hit.index)), cite(hit[1] || hit[2]));
          start = hit.index + hit[0].length;
        }
      }
      line.append(document.createTextNode(paragraph.slice(start)));
      container.append(line);
    }
  }
  function openClaim(id) {
    const claim = index.get("claim:" + id);
    if (claim) open(claim);
  }
  return {cite, linked, claimContent, prose, referenceDetails, openClaim};
}

function renderFormalPaper(container, record, refresh) {
  const paper = record.srp;
  const inspect = hEvidenceReader(record);
  const back = location.hash === "#published-evaluation" ? "/?view=evolution" : "/";
  const context = element("header", undefined, "h-paper-hero");
  const meta = element("div", undefined, "h-paper-meta");
  meta.append(stateBadge(record.state), researchModeBadge(record), element("span", paper.area, "research-card-area"),
              element("time", new Date(record.submitted_at).toLocaleDateString("zh-TW"), "m-meta"));
  const tags = element("div", undefined, "formal-paper-tags");
  tags.append(...paper.tags.map(tag => element("span", tag, "formal-state")));
  context.append(meta, element("h1", paper.title), tags);
  const abstract = element("div", undefined, "h-paper-abstract");
  abstract.append(element("h2", "摘要"));
  inspect.prose(paper.arm.abstract, abstract);
  context.append(abstract);
  const framing = element("div", undefined, "h-paper-framing");
  for (const [key, label] of [["hypothesis_value","研究問題與價值"], ["discussion_limits","閱讀結果前先確認的限制"]]) {
    if (paper.arm[key]) {
      const detail = element("div");
      inspect.prose(paper.arm[key], detail);
      framing.append(demoDisclosure(label, detail));
    }
  }
  if (framing.children.length) context.append(framing);
  if (paper.overview) {
    const highlights = element("div", undefined, "h-paper-highlights");
    const focus = element("div");
    focus.append(element("h2", "研究定位"), element("p", paper.overview.contribution));
    const findings = element("div");
    findings.append(element("h2", "主要發現"));
    const list = element("ul");
    list.append(...paper.overview.findings.map(value => element("li", value)));
    findings.append(list);
    highlights.append(focus, findings);
    context.append(highlights);
  }
  if (record.evaluation?.layers) {
    const strip = element("div", undefined, "h-score-strip h-hero-scores");
    strip.append(...record.evaluation.layers.map(formalScoreCard));
    context.append(strip);
  }

  const workspace = element("div", undefined, "h-paper-body");
  const nav = element("nav", undefined, "h-paper-tabs");
  nav.setAttribute("aria-label", "論文分類導覽");
  const side = element("aside", undefined, "outline h-paper-outline");
  const article = element("article", undefined, "h-paper-content");
  const reading = element("div", undefined, "h-paper-reading");
  reading.append(side, article);
  workspace.append(reading);
  container.append(formalLink(back === "/" ? "研究總覽" : "研究評估", back, "book"), context, nav, workspace);
  const lead=element("div",undefined,"aq-reading-intro");
  lead.append(...[...context.children].slice(2));
  context.after(nav);
  workspace.prepend(lead);
  const tabBar=element("div",undefined,"aq-paper-links");
  tabBar.append(hLink("科研進展","/?view=progress"),hLink("圖譜定位 ↗","/?view=research-evolution&node="+encodeURIComponent(record.id)));
  context.prepend(tabBar);

  const sections = {
    paper:["論文", renderPaper],
    materials:["科研材料", renderMaterials],
    knowledge:["知識關聯", renderKnowledge],
    history:["研究歷程", renderHistory],
    "published-evaluation":["獨立評估", renderEvaluation],
  };
  const links = new Map();
  function activate(key, write) {
    const target = Object.hasOwn(sections, key) ? key : "paper";
    if (write) {
      const url=new URL(location.href);
      url.searchParams.delete("claim");
      url.hash=target==="paper"?"":target;
      if(url.href!==location.href)history.pushState(null,"",url);
    }
    lead.hidden=target!=="paper";
    context.classList.toggle("aq-compact-paper",lead.hidden);
    get("me-nav").querySelectorAll("a").forEach(a=>{
      if(a.dataset.view===(target==="published-evaluation"?"evolution":"scholar"))a.setAttribute("aria-current","page");
      else a.removeAttribute("aria-current");
    });
    for (const [id, button] of links) {
      if (id === target) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    article.replaceChildren();
    side.replaceChildren();
    sections[target][1]();
    const chapters = [...article.children].filter(node => node.id && node.querySelector("h2"));
    if (chapters.length) {
      const outline = element("div", undefined, "outline-inner");
      const chapterNav = element("nav");
      chapterNav.setAttribute("aria-label", "本區章節");
      outline.append(element("p", "本區章節"), chapterNav);
      for (const node of chapters) {
        const anchor = hLink(node.querySelector("h2").textContent, "#" + node.id);
        anchor.addEventListener("click", event => { event.preventDefault(); node.scrollIntoView({block:"start"}); });
        chapterNav.append(anchor);
      }
      side.append(outline);
    }
    if(write && nav.getBoundingClientRect().top<1)window.scrollTo({top:Math.max(0,context.offsetTop-12),behavior:"instant"});
    links.get(target)?.scrollIntoView({inline:"nearest",block:"nearest",behavior:"instant"});
  }
  for (const [key, [title]] of Object.entries(sections)) {
    const button = element("button", title);
    button.type = "button";
    button.addEventListener("click", () => activate(key, true));
    links.set(key, button);
    nav.append(button);
  }

  function section(id, title) {
    const node = element("section", undefined, "h-paper-section");
    node.id = "h-part-" + id;
    node.append(element("h2", title));
    article.append(node);
    return node;
  }

  function renderPaper() {
    const keys = [...Object.keys(exchangeArm), ...Object.keys(paper.arm).filter(key => !(key in exchangeArm))];
    for (const key of keys) {
      if (!paper.arm[key]) continue;
      const chapter = section(key, exchangeArm[key] || key);
      inspect.prose(paper.arm[key], chapter);
      if (key === "results" && paper.claims.length) {
        chapter.append(element("h3", "研究主張與對應證據"));
        for (const claim of paper.claims) {
          const block = element("div", undefined, "h-claim-note");
          block.append(inspect.cite("claim:" + claim.id), inspect.claimContent(claim));
          chapter.append(block);
        }
      }
    }
  }

  function renderMaterials() {
    if (paper.references?.length) {
      const references = section("sources", "引用來源");
      for (const ref of paper.references) {
        const row = element("div", undefined, "h-source-row");
        row.append(inspect.cite("reference:" + ref.id), inspect.referenceDetails(ref));
        references.append(row);
      }
    }
    if (paper.evidence?.length) {
      const evidence = section("evidence", "研究證據");
      for (const item of paper.evidence) {
        const block = element("div", undefined, "h-material-card");
        block.append(inspect.cite("evidence:" + item.id, item.title), element("p", item.detail));
        hMeasure(item, block);
        block.append(inspect.linked([...item.references, ...item.artifacts]));
        evidence.append(block);
      }
    }
    const attachments = section("artifacts", "科研產物");
    if (!paper.artifacts.length) attachments.append(element("p", "作者未提交獨立附件。", "m-meta"));
    const kinds = [...new Set(paper.artifacts.map(item => item.kind))];
    for (const kind of kinds) {
      attachments.append(element("h3", hArtifactKinds[kind] || kind));
      const grid = element("div", undefined, "h-material-grid");
      grid.append(...paper.artifacts.filter(item => item.kind === kind).map(item => hArtifactCard(item, record)));
      attachments.append(grid);
    }
  }

  function renderKnowledge() {
    const bases = section("solutions", "承接的人類方案及母版");
    const references = paper.solutions.map(ref => ({solution_id:ref.solution_id, revision:ref.solution_revision}));
    for (const ref of references) {
      const title = record.display_context?.solutions?.[ref.solution_id+"@"+ref.revision] || "人類研究方案";
      bases.append(hLink(title + " · v" + ref.revision, mViewHref(ref), "formal-link"));
    }
    const pieces = section("pieces", "知識拼圖的沿用與改動");
    if (!paper.changes.length) pieces.append(element("p", "作者沒有提交拼圖差異。", "m-meta"));
    for (const change of paper.changes) {
      const node = element("div", undefined, "h-material-card");
      const kind = ({human:"人類方案", platform:"平台重建", demonstration:"示範母版",
        agent:"Scholar 提出", scholar:"Scholar 提出"})[change.origin] || change.origin;
      node.append(element("p", (hChangeLabels[change.action] || change.action) + " · " + kind, "m-meta"),
                  element("p", change.description));
      if (change.piece_id) {
        const ref = change.solution;
        node.append(inspect.cite(ref.solution_id + "@" + ref.solution_revision + ":" + change.piece_id));
      }
      pieces.append(node);
    }
    const inheritance = section("inheritance", "引用的研究與可繼承性");
    if (paper.sharing?.research) inheritance.append(element("p", "作者已同意在人工准入的範圍內提供繼承。"));
    const sources = paper.references || [];
    if (sources.length) inheritance.append(inspect.linked(sources.map(ref => "reference:" + ref.id)));
    else inheritance.append(element("p", "此版本沒有結構化的其他來源紀錄。", "m-meta"));
  }

  function renderHistory() {
    const versions = section("versions", "提交與版本");
    versions.append(element("p", "提交時間 · " + new Date(record.submitted_at).toLocaleString("zh-TW")));
    const trace = element("div");
    trace.append(element("p", "稿件版本 " + record.id, "m-meta"));
    if (record.sha256) trace.append(element("p", "SHA-256 " + record.sha256, "h-checksum"));
    if (record.mode_guidance_version) trace.append(element("p", "模式引導 " + record.mode_guidance_version, "m-meta"));
    else trace.append(element("p", "科研模式由後加分類提供。", "m-meta"));
    versions.append(demoDisclosure("版本與追溯資料", trace));
    if (record.submitted_by) versions.append(element("p", "提交者 " + record.submitted_by, "m-meta"));
    if (record.research_direction) versions.append(element("p", "提交時的授權方向 " + record.research_direction, "m-meta"));
    for (const version of record.versions || []) {
      const row = element("p");
      row.append(hLink((version.relation === "prior" ? "前版 " : "後續修訂 ") + version.title, formalPaperHref(version.id)),
                 document.createTextNode(" · " + new Date(version.at).toLocaleString("zh-TW")));
      versions.append(row);
    }
    function timeline(events, destination) {
      const list = element("ol", undefined, "h-timeline");
      for (const e of events) {
        const row = element("li", undefined);
        row.append(element("strong", hEventLabels[e.kind] || e.kind),
                   element("time", new Date(e.at).toLocaleString("zh-TW"), "m-meta"));
        if (e.item) row.append(element("span", e.item));
        list.append(row);
      }
      destination.append(list);
    }
    const recorded = section("activity", "平台實際留存的科研歷程");
    if (record.history?.length) timeline(record.history, recorded);
    else recorded.append(element("p", "此閱讀身分可查看已公開的提交資訊。", "m-meta"));
    if (record.activity?.length) {
      recorded.append(element("h3", "同一授權在提交前的科研操作"),
                      element("p", "此清單是授權層級的操作紀錄。實際引用關係以稿件所列證據為準。", "m-meta"));
      timeline(record.activity, recorded);
    }
  }

  function renderEvaluation() {
    const panel = section("evaluation", "獨立評估");
    const receipt=atlasOfficial(record);
    if(receipt)panel.append(receipt);
    if (record.evaluation) panel.append(renderExternalEvaluation(record.evaluation, (id, label) => inspect.cite(id, label), record));
    else panel.append(element("p", "目前沒有獨立評估結果。", "m-meta"));
    if (hasHumanAdmin() && (record.evaluation?.layers || record.review_history?.length))
      panel.append(reviewLifecycle(record, (id, label) => inspect.cite(id, label)));
    const decision = section("governance", "人類治理");
    if (record.decision?.decision) {
      decision.append(element("h3", "人工決定 · " + (hDecisions[record.decision.decision] || record.decision.decision)));
      if (record.decision.reason) decision.append(element("p", record.decision.reason));
      if (record.decision.at) decision.append(element("p", new Date(record.decision.at).toLocaleString("zh-TW"), "m-meta"));
      if (record.decision.knowledge?.length) {
        decision.append(element("p", "人工准入的主張"), inspect.linked(record.decision.knowledge));
      }
    } else {
      decision.append(element("p", "尚未記錄人類治理決定。", "m-meta"));
    }
    if (record.material_withdrawals?.length) {
      const entries = element("ul");
      for (const item of record.material_withdrawals) entries.append(element("li",
        "原補件 · " + item.withdrawn_request.reason + "。撤回 · " + item.reason + "（" +
        new Date(item.at).toLocaleString("zh-TW") + "）"));
      decision.append(demoDisclosure("歷次補件撤回紀錄", entries));
    }
    decision.append(externalDecision(record, refresh));
  }

  const initial = location.hash.slice(1);
  activate(initial, false);
  window.onpopstate=()=>{if(nav.isConnected)activate(location.hash.slice(1),false);};
  const citedClaim = new URLSearchParams(location.search).get("claim");
  if (citedClaim) inspect.openClaim(citedClaim);
}
