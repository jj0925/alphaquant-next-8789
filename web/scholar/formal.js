"use strict";

const formalIcons = {
  account:"M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  link:"M10 13a4 4 0 0 0 6 .5l3-3a4 4 0 0 0-5.7-5.7l-1.7 1.7 M14 11a4 4 0 0 0-6-.5l-3 3a4 4 0 0 0 5.7 5.7l1.7-1.7",
  lab:"M9 3h6 M10 3v7l-5.6 8.4A1.6 1.6 0 0 0 5.7 21h12.6a1.6 1.6 0 0 0 1.3-2.6L14 10V3 M8 15h8",
  queue:"M6 3h9l4 4v14H5V3h1 M14 3v5h5 M8 12h8 M8 16h8",
  trash:"M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 10v7 M14 10v7",
  check:"M20 6 9 17l-5-5",
  book:"M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0 0 4h13 M8 7h7 M8 11h7",
  settings:"M9 3h6l.7 2.8 2 .9 2.6-.8 2 3.7-2.1 2v1l2.1 2-2 3.7-2.6-.8-2 .9-.7 2.6H9l-.7-2.6-2-.9-2.6.8-2-3.7 2.1-2v-1l-2.1-2 2-3.7 2.6.8 2-.9L9 3Z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
};

const researchModeLabels = {exploration:"自由探索", verification:"科研驗證", optimization:"效能突破"};

function researchModeBadge(record) {
  const badge = element("span", researchModeLabels[record.research_mode] || researchModeLabels.exploration, "formal-state");
  badge.classList.add("h-research-mode");
  badge.title = record.research_mode_origin === "authorization" ? "提交時的授權模式" : "後加分類";
  return badge;
}

function formalIcon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns,"svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  icon.setAttribute("fill", "none");
  icon.setAttribute("stroke", "currentColor");
  icon.setAttribute("stroke-width", "1.65");
  icon.setAttribute("stroke-linecap", "round");
  icon.setAttribute("stroke-linejoin", "round");
  const path = document.createElementNS(ns,"path");
  path.setAttribute("d", formalIcons[name]);
  icon.append(path);
  return icon;
}

function formalLink(label, href, icon, count) {
  const link = element("a", undefined, "formal-link");
  link.href = href;
  if (icon) link.append(formalIcon(icon));
  link.append(element("span", label));
  if (count != null) link.append(element("span", String(count), "formal-count"));
  link.title = label;
  return link;
}

function formalHeading(title, description, actions) {
  const head = element("header", undefined, "formal-heading");
  const content = element("div");
  content.append(element("h1", title));
  if (description) content.append(element("p", description, "formal-lead"));
  head.append(content);
  if (actions) head.append(actions);
  return head;
}

function formalEmpty(title, detail, icon) {
  const area = element("div", undefined, "formal-empty");
  area.append(formalIcon(icon), element("h2",title), element("p",detail));
  return area;
}

function stateBadge(state) {
  const badge = element("span", exchangeStates[state] || state, "formal-state");
  badge.dataset.state = state;
  return badge;
}

function renderFormalLibrary(container, records) {
  const tools = element("nav", undefined, "formal-heading-tools");
  tools.setAttribute("aria-label", "研究紀錄分類");
  if (hasHumanAdmin()) tools.append(formalLink("評估佇列","/?view=evolution","queue",records.queue.length));
  if (humanBackendOnline) tools.append(formalLink("垃圾桶","/?view=trash","trash",records.trash.length));
  container.append(formalHeading("研究總覽", "已發表的科研成果與獨立評估。", tools));
  if (!records.admitted.length) {
    const area = formalEmpty("尚未有正式發表的研究", "完成評估與人工准入後，論文將刊載於此。", "book");
    area.append(formalLink("探索人類研究與示範母版", "/?view=memory"));
    container.append(area);
    return;
  }
  renderFormalPublications(container,records.admitted,false);
}

function renderFormalPublications(container, papers, evaluation) {
  renderResearchShelf(container, papers, evaluation ? "已發表評估" : "已發表研究", evaluation);
}

function formalPaperHref(id, evaluation = false) {
  return "/?view=paper&id=" + encodeURIComponent(id) + (evaluation ? "#published-evaluation" : "");
}

function formalScoreCard(layer) {
  const block = element("div", undefined, "h-score-cell");
  block.append(element("span", layer.title),
               element("strong", layer.score == null ? "—" : layer.score.toFixed(2) + "／5"));
  if (layer.score != null) {
    const meter = element("meter", undefined, "formal-meter");
    meter.min = 0;
    meter.max = 5;
    meter.value = layer.score;
    meter.setAttribute("aria-label", layer.title + "，滿分 5");
    block.append(meter);
  }
  block.append(element("small", layer.scored + "／" + layer.total + " 項已評分"));
  return block;
}

function formalResearchCard(item, evaluation) {
  const card = element("article", undefined, "research-card h-research-card");
  const meta = element("div", undefined, "research-card-meta");
  if (item.area) meta.append(element("span", item.area, "research-card-area"));
  meta.append(stateBadge(item.state), researchModeBadge(item));
  const title = element("h3");
  const link = element("a", item.title, "research-card-link");
  link.href = formalPaperHref(item.id, evaluation);
  title.append(link);
  card.append(meta, title);
  if(item.atlas?.official) {
    const mark=item.atlas.official;
    const stamp=element("div",undefined,"aq-shelf-score");
    stamp.append(element("strong",h2Auc(mark.private)),element("span","Kaggle Private AUC"),element("small","#"+mark.id));
    card.append(stamp);
  }
  if (item.atlas?.annotation?.summary || item.finding || item.abstract) card.append(element("p",
    item.atlas?.annotation?.summary || item.finding || item.abstract, "h-card-abstract"));
  if (item.abstract && item.finding && item.abstract !== item.finding) {
    card.append(element("p", item.abstract, "h-card-context"));
  }
  const tags = element("div", undefined, "formal-paper-tags");
  tags.append(...(item.tags || []).map(tag => element("span", tag, "formal-state")));
  if (tags.children.length) card.append(tags);
  if (item.solutions?.length) {
    card.append(element("p", "人類方案  " + item.solutions.map(ref => ref.title + " v" + ref.solution_revision).join("、"), "m-meta h-card-solutions"));
  }
  if (item.scores?.length) {
    const metrics = element("div", undefined, "h-score-strip");
    metrics.append(...item.scores.map(formalScoreCard));
    card.append(metrics);
  }
  if (item.review_note) {
    const label = item.state === "needs_material" ? "待補件" : "審查摘要";
    card.append(element("p", label + "  " + item.review_note, "h-review-note"));
  }
  const foot = element("div", undefined, "h-card-foot");
  if (item.counts) {
    const {claims, evidence, artifacts} = item.counts;
    foot.append(element("span", claims + " 項主張 · " + evidence + " 項證據 · " + artifacts + " 份產物"));
  }
  foot.append(element("time", new Date(item.submitted_at).toLocaleDateString("zh-TW")));
  card.append(foot);
  return card;
}

function renderResearchShelf(container, papers, heading, evaluation) {
  const samples=papers.filter(item=>item.engineering_sample);
  papers=papers.filter(item=>!item.engineering_sample);
  const shelf = element("div", undefined, "formal-shelf");
  const header = element("div", undefined, "formal-shelf-head");
  const result = element("p", undefined, "m-meta");
  result.setAttribute("aria-live", "polite");
  header.append(element("h2", heading), result);
  const form = element("form", undefined, "library-filters");
  form.setAttribute("aria-label", "搜尋與篩選研究");
  const query = element("input");
  query.type = "search";
  query.placeholder = "標題、主張、領域或方案";
  const search = element("label", "搜尋研究");
  search.append(query);
  form.append(search);
  function filter(label, values) {
    const select = element("select");
    const all = element("option", "全部");
    all.value = "";
    select.append(all);
    for (const [value, text] of values) {
      const option = element("option", text);
      option.value = value;
      select.append(option);
    }
    const field = element("label", label);
    field.append(select);
    form.append(field);
    return select;
  }
  const choices = values => Array.from(new Set(values.filter(Boolean))).sort().map(value => [value, value]);
  const area = filter("研究領域", choices(papers.map(item => item.area)));
  const tag = filter("成果標籤", choices(papers.flatMap(item => item.tags || [])));
  const mode = filter("科研模式", Object.entries(researchModeLabels));
  const state = filter("發表與評估狀態", Array.from(new Set(papers.map(item => item.state))).map(key => [key, exchangeStates[key] || key]));
  const grid = element("div", undefined, "library-grid");
  function refresh() {
    const terms = query.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const matches = papers.filter(item => {
      const text = [item.title, item.area, item.finding, item.abstract, item.atlas?.annotation?.label, item.atlas?.annotation?.summary, ...(item.tags || []),
        ...(item.solutions || []).map(ref => ref.title)].join(" ").toLocaleLowerCase();
      return (!area.value || item.area === area.value) && (!tag.value || item.tags?.includes(tag.value))
        && (!mode.value || (item.research_mode || "exploration") === mode.value)
        && (!state.value || item.state === state.value) && terms.every(term => text.includes(term));
    });
    result.textContent = matches.length + "／" + papers.length + " 篇";
    grid.replaceChildren(...matches.map(item => formalResearchCard(item, evaluation)));
    if (!matches.length) grid.append(element("p", "目前沒有符合條件的研究。", "m-meta"));
  }
  form.addEventListener("input", refresh);
  form.addEventListener("submit", event => { event.preventDefault(); refresh(); });
  refresh();
  shelf.append(header, form, grid);
  container.append(shelf);
  if(samples.length) {
    const examples=element("div",undefined,"library-grid");
    examples.append(...samples.map(item=>formalResearchCard(item,evaluation)));
    container.append(demoDisclosure("工程驗收範例 · 不計入科研成果",examples));
  }
}

function formalFlow() {
  const flow = element("ol", undefined, "formal-flow");
  flow.setAttribute("aria-label","Agent 科研流程");
  for (const [symbol, title] of [["link","授權連線"],["lab","自主研究"],["check","提交與評估"]]) {
    const step = element("li");
    step.append(formalIcon(symbol), element("span",title));
    flow.append(step);
  }
  return flow;
}

function modePreview(mode) {
  const preview = element("details", undefined, "formal-guide");
  preview.append(element("summary", "閱讀 Agent 收到的科研引導"));
  const content = element("div");
  preview.append(content);
  let requested;
  async function update() {
    if (!preview.open || requested === mode.value) return;
    const selected = mode.value;
    requested = selected;
    content.replaceChildren();
    try {
      const guide = await exchangeReply("guidance?" + new URLSearchParams({mode:selected}));
      if (requested !== selected) return;
      content.append(element("p", guide.mission), element("p", guide.scope, "m-meta"));
      for (const item of guide.start) content.append(element("p", item));
      const verification = guide.verification;
      const evidenceGuide = verification && {title:verification.title, text:[...verification.before_research, verification.preflight]};
      for (const part of [guide.mode_guidance, guide.research, guide.evidence, evidenceGuide, guide.handoff].filter(Boolean)) {
        content.append(element("h3", part.title));
        for (const item of part.text) content.append(element("p", item));
      }
    } catch (error) {
      if (requested === selected) {
        requested = undefined;
        content.append(element("p",error.message,"exchange-notice"));
      }
    }
  }
  preview.addEventListener("toggle", update);
  mode.addEventListener("change", update);
  return preview;
}

function setupConnection(catalog, onCreated) {
  const section = element("section", undefined, "formal-connect");
  section.append(element("h2","建立科研連線"), element("p","預設讓 Agent 自主選題，授權目前收錄的人類方案，有效 24 小時。","formal-lead"), formalFlow());
  const form = element("form");
  const advanced = element("details", undefined, "formal-advanced");
  advanced.append(element("summary", "進階設定"));
  const fields = grantFields(catalog);
  advanced.append(fields.panel);
  const button = element("button","取得科研連線","exchange-button exchange-primary");
  const result = element("div", undefined, "formal-invite");
  const notice = element("p",undefined,"exchange-notice");
  notice.setAttribute("role","status");
  form.append(button,advanced,result,notice);
  section.append(modePreview(fields.mode));
  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    notice.textContent = "";
    result.replaceChildren();
    try {
      const invite = await exchangeReply("connections", fields.values());
      showGrantLink(result, invite.invitation_url, notice);
      result.append(exchangeButton("本次引導", async () => {
        try {
          // The bearer stays in the request header and in the invitation field.
          const link = new URL(invite.invitation_url);
          if (link.origin !== location.origin) {
            const guide = await exchangeReply("guidance?" + new URLSearchParams({mode:invite.research_mode}));
            const detail = demoDisclosure("本次授權的模式引導", element("div"));
            const content = detail.lastElementChild;
            content.append(element("p", guide.mode_guidance.title));
            for (const item of guide.mode_guidance.text) content.append(element("p", item));
            detail.open = true;
            result.querySelector("details")?.remove();
            result.append(detail);
            return;
          }
          const response = await fetch("/api/s/onboarding", {
            headers:{Authorization:"Bearer " + link.hash.slice(1)}, cache:"no-store", redirect:"error",
          });
          if (!response.ok) throw new Error("目前無法預覽這次授權，請確認有效時間。");
          const guide = await response.json();
          const body = element("div");
          body.append(researchModeBadge(guide), element("p",guide.mission),element("p","方向 · " + guide.direction,"m-meta"));
          body.append(element("h3", guide.mode_guidance.title));
          for (const item of guide.mode_guidance.text) body.append(element("p", item));
          for (const plan of guide.solutions) {
            body.append(element("h3",plan.title + " · v" + plan.solution_revision));
            if (plan.authorized_brief) body.append(element("p",plan.authorized_brief.goal));
          }
          const end = demoDisclosure("完整本次引導與資料簡介",
            element("pre",JSON.stringify(guide,null,2),"formal-guide-text"));
          body.append(end);
          section.querySelector(".formal-invitation-guide")?.remove();
          const panel = demoDisclosure("本次 Agent 科研引導",body);
          panel.classList.add("formal-invitation-guide");
          panel.open = true;
          section.append(panel);
        } catch (error) {
          notice.textContent = error.message;
        }
      }));
      notice.textContent="連結已就緒，請私下交給受託的 Agent。";
      await onCreated();
    } catch(error) {
      notice.textContent=error.message;
    } finally {
      button.disabled=false;
    }
  });
  section.append(form);
  return section;
}

function grantFields(catalog, record) {
  const settings = element("div", undefined, "formal-settings");
  const mode = element("select");
  mode.setAttribute("aria-label", "科研模式");
  for (const [key, label] of Object.entries(researchModeLabels)) {
    const option = element("option", label);
    option.value = key;
    mode.append(option);
  }
  mode.value = record?.research_mode || "exploration";
  const modeLabel = element("label", "科研模式");
  modeLabel.append(mode);
  const direction = element("input");
  direction.placeholder = "例如 檢驗還款行為特徵";
  direction.maxLength = 120;
  direction.value = record?.title || "";
  const directionLabel = element("label", "研究方向（選填）");
  directionLabel.append(direction);
  const duration = element("input");
  duration.type = "number";
  duration.min = 1;
  duration.max = 168;
  duration.step = 1;
  duration.required = true;
  duration.value = 24;
  const expiryLabel = element("label", "從現在起有效（小時）");
  expiryLabel.append(duration);
  settings.append(modeLabel,directionLabel,expiryLabel);
  const solutions = element("fieldset");
  solutions.append(element("legend","授權方案"));
  const options = new Map();
  const refKey = ref => ref.solution_id + "@" + ref.solution_revision;
  for (const s of catalog.solutions) {
    const ref={solution_id:s.ref.solution_id,solution_revision:s.ref.revision};
    options.set(refKey(ref), {ref, title:s.title});
  }
  const previous = new Set((record?.refs || []).map(refKey));
  for (const ref of record?.refs || []) {
    if (!options.has(refKey(ref))) options.set(refKey(ref), {ref,title:ref.solution_id});
  }
  const flags = [];
  for (const {ref,title} of options.values()) {
    const check = element("input");
    check.type = "checkbox";
    check.checked = !record || previous.has(refKey(ref));
    const label = element("label",undefined,"exchange-check");
    label.append(check,element("span",title+" · v"+ref.solution_revision));
    solutions.append(label);
    flags.push([ref,check]);
  }
  settings.append(solutions);
  const local = element("input");
  local.type = "checkbox";
  const canUseLocalResources = hasHumanAdmin() && !humanCloud;
  if (canUseLocalResources) {
    local.checked = Boolean(record?.local_resources);
    const label = element("label",undefined,"exchange-check");
    label.append(local,element("span","允許本機受限示範資源"));
    settings.append(label);
  }
  const development = element("select");
  const canChooseDevelopment = hasHumanAdmin();
  if (canChooseDevelopment) {
    const label = element("label","Agent 雲端開發資源");
    const summary = element("option","摘要與已公開科研資源");
    summary.value = "";
    development.append(summary);
    for (const release of catalog.developmentOptions || []) {
      const option = element("option",release.id + " · " + release.files + " 項");
      option.value = release.id;
      development.append(option);
    }
    if (record?.development_release && !Array.from(development.options).some(o=>o.value===record.development_release)) {
      const previous = element("option", record.development_release + "（目前無可用檔案）");
      previous.value = record.development_release;
      development.append(previous);
    }
    development.value = record?.development_release || "";
    development.addEventListener("change", () => { if (development.value) local.checked = false; });
    local.addEventListener("change", () => { if (local.checked) development.value = ""; });
    label.append(development);
    settings.append(label);
    if (!(catalog.developmentOptions || []).length) {
      settings.append(element("p",catalog.developmentError || "目前沒有核准給外部 Agent 的開發資源包。","m-meta"));
    }
  }
  function values() {
    const hours = duration.valueAsNumber;
    if (!Number.isInteger(hours) || hours < 1 || hours > 168) {
      throw new Error("有效期限須為 1～168 小時的整數。");
    }
    const selected = flags.filter(([,check])=>check.checked).map(([ref])=>ref);
    if (!selected.length) throw new Error("請至少勾選一個授權方案。");
    const payload = {research_mode:mode.value, title:direction.value, hours,
      solutions:selected, local_resources:canUseLocalResources && local.checked};
    if (canChooseDevelopment && (development.value || record?.development_release)) {
      payload.development_release = development.value;
    }
    return payload;
  }
  return {panel:settings, mode, values};
}

function showGrantLink(target, url, notice) {
  const field = element("input");
  field.readOnly = true;
  field.value = url;
  field.setAttribute("aria-label","Agent 科研連結");
  const copy = exchangeButton("複製連結", async () => {
    try {
      await navigator.clipboard.writeText(field.value);
      notice.textContent="已複製，可交給你的 Agent。";
    } catch {
      field.select();
      notice.textContent="已選取連結，可手動複製。";
    }
  });
  target.replaceChildren(field,copy);
}

function connectionStatus(record) {
  return record.revoked ? "revoked" : record.expires > Date.now()/1000 ? "active" : "expired";
}

function renderOwnership(container, records, refresh, catalog, settings) {
  container.replaceChildren();
  const connections = element("section",undefined,"formal-activity");
  connections.append(element("h2","我的授權"));
  const labels = {active:"有效", expired:"已過期", revoked:"已撤銷"};
  const filters = element("div", undefined, "h-grant-filters");
  const search = element("input");
  search.type = "search";
  search.placeholder = "搜尋研究方向或方案";
  search.value = settings.query;
  search.setAttribute("aria-label","搜尋授權");
  const status = element("select");
  status.setAttribute("aria-label","授權狀態");
  for (const [key,label] of [["","所有狀態"], ...Object.entries(labels)]) {
    const option = element("option",label);
    option.value = key;
    status.append(option);
  }
  status.value = settings.status;
  const list = element("div", undefined, "h-grant-list");
  filters.append(search,status);
  connections.append(filters,list);
  function redraw() {
    const matches = records.connections.filter(record => (!settings.status || settings.status === connectionStatus(record)) &&
      [record.title,...(record.refs || []).map(ref=>ref.solution_id)].join(" ").toLocaleLowerCase().includes(settings.query.trim().toLocaleLowerCase()));
    list.replaceChildren();
    if (!matches.length) list.append(element("p","沒有符合條件的科研連線。","m-meta"));
    for (const record of matches.slice(0,settings.limit)) list.append(connectionRow(record));
    if (matches.length > settings.limit) {
      list.append(exchangeButton("顯示更多（餘 " + (matches.length - settings.limit) + " 筆）", () => {
        settings.limit += 8;
        redraw();
      }));
    }
  }
  search.addEventListener("input", ()=>{ settings.query=search.value; settings.limit=8; redraw(); });
  status.addEventListener("change", ()=>{ settings.status=status.value; settings.limit=8; redraw(); });
  function connectionRow(record) {
    const state = connectionStatus(record);
    const row = element("details",undefined,"h-grant");
    row.open = settings.openId === record.id;
    const head = element("summary");
    head.append(element("strong",record.title), element("span",labels[state],"formal-state"), researchModeBadge(record));
    const body = element("div",undefined,"h-grant-body");
    const expiry = new Date(record.expires*1000).toLocaleString("zh-TW");
    body.append(element("p","有效期限 " + expiry));
    if (record.created) body.append(element("p","建立 " + new Date(record.created).toLocaleString("zh-TW"),"m-meta"));
    const plans = (record.refs || []).map(ref=>{
      const match = catalog.solutions.find(item=>item.ref.solution_id===ref.solution_id && item.ref.revision===ref.solution_revision);
      return (match?.title || ref.solution_id)+" v"+ref.solution_revision;
    });
    if (plans.length) body.append(element("p","授權方案 " + plans.join("、")));
    const resourceScope = record.development_release ? "Agent 開發資源 · " + record.development_release :
      record.local_resources ? "本機受限示範資源" : "可公開交換的研究資源";
    body.append(element("p","資源權限 · " + resourceScope,"m-meta"));
    const invite = element("div",undefined,"formal-invite");
    const notice = element("p",undefined,"exchange-notice");
    notice.setAttribute("role","status");
    const url = settings.links.get(record.id);
    if (url && state === "active") {
      showGrantLink(invite,url,notice);
      notice.textContent="新連結已產生，舊連結已失效。";
    }
    const actions = element("div",undefined,"formal-heading-tools");
    const edit = element("div");
    const canEdit = state !== "revoked" && (!record.local_resources || (hasHumanAdmin() && !humanCloud)) &&
      (!record.development_release || hasHumanAdmin());
    let busy = false;
    async function run(button, route, data) {
      if (busy) return;
      busy = true;
      let issued = false;
      button.disabled = true;
      try {
        const result = await exchangeReply(route,{id:record.id,...data});
        if (result.invitation_url) {
          issued = true;
          settings.links.set(record.id,result.invitation_url);
          settings.query="";
          settings.status="";
          settings.openId=record.id;
          settings.limit=Math.max(settings.limit,records.connections.findIndex(item=>item.id===record.id)+1);
          showGrantLink(invite,result.invitation_url,notice);
          notice.textContent="新連結已產生，舊連結已失效。";
        } else {
          settings.links.delete(record.id);
          invite.replaceChildren();
        }
        await refresh();
      } catch(error) {
        notice.textContent=(issued ? "新連結可複製。清單讀取未完成。 " : "") + error.message;
      } finally {
        button.disabled=false;
        busy=false;
      }
    }
    if (canEdit && state === "active") {
      actions.append(exchangeButton("重新產生連結",event=>{
        if (confirm("重新產生後，原連結立即失效，現有有效期限維持原樣。確定繼續？")) {
          return run(event.currentTarget,"connections/rotate",{});
        }
      }));
    }
    if (canEdit) {
      const form = element("form",undefined,"h-grant-edit");
      const fields = grantFields(catalog,record);
      const submit = element("button","儲存並產生新連結","exchange-button exchange-primary");
      submit.type="submit";
      form.append(fields.panel,modePreview(fields.mode),element("p","儲存將更新授權並立即停用原連結。請將新連結交給受託的 Agent。","m-meta"),submit);
      form.addEventListener("submit",event=>{
        event.preventDefault();
        try {
          const payload = fields.values();
          if (confirm("儲存授權並停用原連結？")) run(submit,"connections/update",payload);
        } catch (error) {
          notice.textContent = error.message;
        }
      });
      edit.append(demoDisclosure(state === "expired" ? "調整設定並續期" : "修改授權",form));
    } else if (record.local_resources && state !== "revoked") {
      edit.append(element("p","受限資源授權請在本機管理。","m-meta"));
    }
    if (state === "active") actions.append(exchangeButton("撤銷",event=>{
      if (confirm("撤銷此授權？目前連結將立即失效。")) return run(event.currentTarget,"revoke",{});
    }));
    actions.append(exchangeButton("從清單移除",event=>{
      if (confirm("從清單移除並停用此連線？已提交研究、附件、評估與歷史追溯均可保留。")) {
        return run(event.currentTarget,"connections/hide",{});
      }
    }));
    body.append(invite,notice,actions,edit);
    row.append(head,body);
    head.addEventListener("click",()=>{ settings.openId=row.open ? null : record.id; });
    return row;
  }
  redraw();
  const submissions = element("section",undefined,"formal-activity");
  submissions.append(element("h2","我的研究提交"));
  if (!records.submissions.length) submissions.append(element("p","Agent 交付後，此處會顯示進度。","m-meta"));
  for (const record of records.submissions) {
    const row = element("div",undefined,"formal-activity-row");
    row.append(formalLink(record.title, "/?view=paper&id="+encodeURIComponent(record.id)),stateBadge(record.state));
    submissions.append(row);
  }
  container.append(connections,submissions);
}

function renderFormalQueue(container, records, rubric) {
  const tools = element("nav",undefined,"formal-heading-tools");
  tools.append(formalLink("研究總覽","/","book"),formalLink("垃圾桶","/?view=trash","trash",records.trash.length));
  container.append(formalHeading("評估佇列", "核對證據、閱讀獨立評估及決定准入。", tools), renderRubric(rubric));
  if (records.queue.length) renderResearchShelf(container, records.queue, "待處置研究", true);
  else container.append(formalEmpty("目前沒有待處置研究","新提交的正式研究會出現在這裡。","queue"));
}

async function renderFormalPage() {
  document.body.classList.add("formal-mode");
  get("footer-scope").textContent = "科研協作平台";
  const params = new URLSearchParams(location.search);
  const requested = params.get("view");
  const page = params.has("case") ? "retired" : (requested || "scholar");
  document.body.dataset.section=page;
  enableMeNav(page==="paper"?(location.hash==="#published-evaluation"?"evolution":"scholar"):page);
  get("me-nav").querySelector("[data-view='evolution']").hidden = !humanRole;
  get("me-nav").querySelector("[data-view='progress']").hidden = !humanRole;
  get("me-nav").querySelector("[data-view='research-evolution']").hidden = !humanRole;
  const account = get("human-workspace");
  if (humanRole) {
    account.replaceChildren(formalIcon("account"), element("span", "個人科研空間"));
    if (page==="workspace") account.setAttribute("aria-current","page");
  }
  const gear = get("human-members");
  if (gear && !gear.hidden) {
    gear.replaceChildren(formalIcon("settings"));
    gear.setAttribute("aria-current", page==="members" ? "page" : "false");
  }
  const container = get("me-page");
  container.hidden = false;
  container.classList.add("formal-page");
  container.replaceChildren();
  if(document.body.hasAttribute("data-presentation")){
    get("human-sign-up").hidden=true;
    get("human-members").hidden=true;
    get("human-workspace").hidden=true;
    if(humanRole){
      const badge=get("human-role");
      badge.textContent="唯讀展示";badge.hidden=false;badge.title="獨立副本，無法變更正式資料";
    }
  }
  get("loading").hidden = true;
  if (page === "retired") {
    container.append(formalHeading("找不到研究", "此研究版本不在現行科研環境中。"),
                     formalLink("返回研究總覽","/","book"));
    return;
  }
  if (!humanRole && !humanBackendOnline) {
    container.append(formalHeading("AlphaQuant 研究空間","本機服務暫時離線。有效的閱讀授權才能開啟科研快照。"));
    return;
  }
  if (!humanRole) {
    atlasWelcome(container);
    return;
  }
  if (!humanBackendOnline && ["workspace","trash"].includes(page)) {
    container.append(formalHeading("研發服務暫停","可繼續閱讀已同步的研究與人類方案。"),
                     formalLink("返回研究總覽","/","book"));
    return;
  }
  try {
    if (page==="members") {
      document.title="研究成員權限 · AlphaQuant";
      await renderMemberSettings(container, renderFormalPage);
      return;
    }
    if (page==="memory") {
      await renderSolutionCatalog(container);
      return;
    }
    if (page==="paper") {
      const record=await exchangeReply("record?"+new URLSearchParams({id:params.get("id")||""}));
      document.title=record.srp.title+" · AlphaQuant";
      renderFormalPaper(container, record, renderFormalPage);
      return;
    }
    if (page==="research-evolution") {
      document.title="科研演化 · AlphaQuant";
      if (!humanBackendOnline) container.append(formalHeading("科研演化","重新連線後可查看最新演化。"));
      else await renderResearchEvolution(container);
      return;
    }
    if (page==="progress") {
      document.title="科研進展 · AlphaQuant";
      if (!humanBackendOnline) container.append(formalHeading("科研進展","重新連線後可查看最新進展。"));
      else {
        const [progress, evolution] = await Promise.all([
          exchangeReply("progress-v2"), exchangeReply("research-evolution").catch(()=>null)
        ]);
        renderResearchProgressV2(container, progress, evolution);
      }
      return;
    }
    const records=await exchangeReply("records");
    if(humanBackendOnline && ["scholar","evolution"].includes(page)){
      const graph=await exchangeReply("research-evolution").catch(()=>null);
      const index=new Map((graph?.nodes||[]).map(n=>[n.id,n]));
      for(const item of records.admitted)item.atlas=index.get(item.id);
    }
    if (page==="workspace") {
      document.title="個人科研空間 · AlphaQuant";
      const solutions=await readSolutionCatalog("solutions");
      const catalog={...solutions,developmentOptions:records.development_options,developmentError:records.development_error};
      container.append(formalHeading("個人科研空間",humanUsername));
      const activity=element("div",undefined,"formal-workspace-activity");
      const state={query:"",status:"",limit:8,openId:null,links:new Map()};
      const refresh=async()=>renderOwnership(activity,await exchangeReply("records"),refresh,catalog,state);
      container.append(setupConnection(catalog,refresh),activity);
      if (hasHumanAdmin()) await renderRemoteDevelopment(container);
      renderOwnership(activity,records,refresh,catalog,state);
    } else if (page==="evolution") {
      document.title="研究評估 · AlphaQuant";
      if (hasHumanAdmin()) {
        renderFormalQueue(container,records,await exchangeReply("rubric"));
      } else {
        container.append(formalHeading("研究評估","閱讀已發表研究附帶的獨立評估。"));
        if (records.admitted.length) renderFormalPublications(container,records.admitted,true);
        else container.append(formalEmpty("尚未有已發表的評估","通過人工准入後，評估報告會顯示在這裡。","check"));
      }
    } else if (page==="trash") {
      document.title="垃圾桶 · AlphaQuant";
      const tools=element("nav",undefined,"formal-heading-tools");
      tools.append(formalLink("研究總覽","/","book"));
      if (hasHumanAdmin()) tools.append(formalLink("評估佇列","/?view=evolution","queue",records.queue.length));
      container.append(formalHeading("垃圾桶","保留退回的研究與審查理由。",tools));
      if (records.trash.length) exchangeResearchList(container,records.trash,renderFormalPage);
      else container.append(formalEmpty("目前沒有退回的研究","這裡會列出你有權閱讀的退回紀錄。","trash"));
    } else {
      document.title="研究總覽 · AlphaQuant";
      renderFormalLibrary(container,records);
    }
  } catch(error) {
    container.append(element("p",error.message,"exchange-notice"));
  }
}
