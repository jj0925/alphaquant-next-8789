"use strict";

const libraryFields = ["q", "area", "tag", "status"];
const libraryTypes = {
  preliminary_investigation:"前置調查", research_gap:"研究缺口", proposal:"研究提案"
};
const libraryReviewLabels = {
  pending_review:"待科學審查", in_review:"科學審查中", reviewed:"已完成科學審查"
};

function researchLibraryUrl(filters, caseId) {
  const params = new URLSearchParams();
  if (caseId) params.set("case", caseId);
  for (const field of libraryFields) {
    const value = filters.get(field);
    if (value) params.set(field, value);
  }
  return params.size ? "/?" + params : "/";
}

function showResearchLibraryBack() {
  const params = new URLSearchParams(location.search);
  const fromTrash = params.get("from") === "trash";
  const url = fromTrash ? "/?view=trash" : researchLibraryUrl(params);
  const back = get("library-back");
  back.href = url;
  if (fromTrash) back.textContent = "← 返回垃圾桶";
  back.hidden = false;
  document.querySelector(".brand").href = url;
}

function libraryTags(research) {
  return [...new Set([research.primary_tag, ...research.secondary_tags].filter(Boolean))];
}

function libraryArea(research) {
  return areaNames[research.area] || "未分類";
}

function libraryReview(research) {
  return libraryReviewLabels[research.review_status] || "審查狀態未提供";
}

function makeResearchCard({case:caseId, research}, filters, {trash = false, controls = false} = {}) {
  const card = element("article", undefined, "research-card");
  const top = element("div", undefined, "research-card-meta");
  top.append(element("span", libraryArea(research), "research-card-area"));
  if (libraryTypes[research.type]) {
    top.append(element("span", libraryTypes[research.type], "research-card-type"));
  }
  const heading = element("h2");
  const title = element("a", research.title || "未命名研究", "research-card-link");
  title.href = researchLibraryUrl(filters, caseId) + (trash ? "&from=trash" : "");
  heading.append(title);
  card.append(top, heading);
  if (research.summary) card.append(element("p", research.summary, "research-card-summary"));
  if (research.contribution) {
    const contribution = element("p", undefined, "research-card-summary");
    contribution.append(element("strong", "核心貢獻 "), document.createTextNode(research.contribution));
    card.append(contribution);
  }
  const tags = libraryTags(research);
  if (tags.length) {
    const list = element("ul", undefined, "research-card-tags");
    list.setAttribute("aria-label", "成果標籤");
    for (const tag of tags) {
      const chip = element("li", tag, tag === research.primary_tag ? "primary-tag" : undefined);
      if (tag === research.primary_tag) chip.setAttribute("aria-label", "主要標籤 " + tag);
      list.append(chip);
    }
    card.append(list);
  }
  const footer = element("div", undefined, "research-card-footer");
  const resources = element("div", undefined, "research-card-resources");
  resources.append(element("span", `${research.evidence_count} 項證據`),
    element("span", research.artifact_count ? `${research.artifact_count} 份產物` : "無產物"));
  footer.append(element("span", libraryReview(research), "research-card-status"), resources);
  card.append(footer);
  if (controls) {
    const button = element("button", trash ? "還原" : "移至垃圾桶", "research-visibility-button");
    button.type = "button";
    button.addEventListener("click", () => changeResearchVisibility(research, !trash, button));
    card.append(button);
  }
  return card;
}

async function changeResearchVisibility(research, trashed, button) {
  const action = trashed ? "移至垃圾桶" : "還原到研究總覽";
  const detail = trashed ? "論文與研究紀錄會保留。放在垃圾桶期間，M 的即時檢索會排除這份研究。"
                          : "這只還原展示。M 的准入仍依原有審查與授權。";
  if (!window.confirm(`將「${research.title}」${action}？\n\n${detail}`)) return;
  const keyName = "alphaquant-local-h-operator";
  const key = !humanLoginEnabled
    ? sessionStorage.getItem(keyName) || window.prompt("請輸入操作者憑證。") : null;
  if (!humanLoginEnabled && !key?.trim()) return;
  button.disabled = true;
  try {
    await meRequest("visibility", {method:"POST",
      headers:{"Content-Type":"application/json", ...(key ? {"X-Review-Operator":key.trim()} : {})},
      body:JSON.stringify({submission_id:research.revision_id, trashed})});
    if (key) sessionStorage.setItem(keyName,key.trim());
    location.reload();
  } catch (error) {
    if (key) sessionStorage.removeItem(keyName);
    button.disabled = false;
    window.alert(error.message);
  }
}

function renderResearchTrash(view) {
  document.title = "垃圾桶 · AlphaQuant";
  const container = get("me-page");
  container.hidden = false;
  get("loading").hidden = true;
  container.append(meHeading("垃圾桶", "可閱讀與還原歷史論文。放在這裡的論文會從 M 的即時檢索排除，E 審查狀態照原紀錄呈現。"));
  const back = element("a", "← 返回研究總覽", "me-link");
  back.href = "/";
  container.append(back);
  const studies = view.trashed || [];
  const restricted = view.restricted?.trash || 0;
  container.append(element("p", `${view.trash_count ?? studies.length} 篇論文`, "library-trash-count"));
  if (view.protected_archive) {
    const message = restricted
      ? `${studies.length} 篇可直接閱讀，${restricted} 篇深度研究需私人閱讀權限`
      : "論文管理須以管理者身分登入。 ";
    container.append(loginNotice(message));
  }
  if (!studies.length) return;
  const results = element("div", undefined, "library-grid");
  results.append(...studies.map(study => makeResearchCard(study,new URLSearchParams(),
    {trash:true, controls:view.visibility_controls && (!humanLoginEnabled || hasHumanAdmin())})));
  container.append(results);
}

function renderResearchLibrary(view) {
  const {studies} = view;
  document.title = "研究總覽 · AlphaQuant";
  const entries = studies.filter(study => study.research);
  const form = get("library-filters");
  const results = get("library-results");
  const reset = get("library-reset");
  const empty = get("library-empty");
  const fields = new Map(libraryFields.map(field => [field, get("library-" + (field === "q" ? "query" : field))]));
  const restored = new URLSearchParams(location.search);
  const addOptions = (field, valueFor, labelFor) => {
    const select = fields.get(field);
    const choices = new Map(entries.map(({research}) => [valueFor(research), labelFor(research)]));
    for (const [value,label] of [...choices].sort((a,b) => a[1].localeCompare(b[1], "zh-TW"))) {
      if (!value) continue;
      const option = element("option", label);
      option.value = value;
      select.add(option);
    }
  };
  addOptions("area", research => research.area || "unclassified", libraryArea);
  addOptions("status", research => research.review_status || "unknown", libraryReview);
  const tags = [...new Set(entries.flatMap(({research}) => libraryTags(research)))];
  for (const tag of tags.sort((a,b) => a.localeCompare(b,"zh-TW"))) {
    const option = element("option", tag);
    option.value = tag;
    fields.get("tag").add(option);
  }

  for (const [field, control] of fields) {
    control.value = restored.get(field) || "";
    if (control.selectedIndex === -1) control.selectedIndex = 0;
  }
  const normalize = text => text.normalize("NFKC").toLocaleLowerCase("zh-TW");
  const indexed = entries.map(study => {
    const r = study.research;
    const searchText = normalize([r.title, r.summary, r.contribution, libraryArea(r),
      libraryTypes[r.type], ...libraryTags(r)].filter(Boolean).join(" "));
    return {study, searchText};
  });
  const applyFilters = () => {
    const filters = new URLSearchParams([...fields].map(([field, control]) => [field, control.value.trim()]));
    const terms = normalize(filters.get("q")).split(/\s+/u).filter(Boolean);
    const area = filters.get("area");
    const tag = filters.get("tag");
    const status = filters.get("status");
    const matches = indexed.filter(({study:{research:r},searchText}) =>
      (!area || area === (r.area || "unclassified")) &&
      (!tag || libraryTags(r).includes(tag)) &&
      (!status || status === (r.review_status || "unknown")) &&
      terms.every(term => searchText.includes(term)));
    results.replaceChildren(...matches.map(({study}) => makeResearchCard(study,filters,{controls:view.visibility_controls && (!humanLoginEnabled || hasHumanAdmin())})));
    get("library-count").textContent = matches.length === entries.length ?
      `${entries.length} 份私人研究` : `${matches.length} ／ ${entries.length} 份研究`;
    empty.hidden = matches.length !== 0;
    if (!entries.length && view.me) {
      empty.textContent = view.restricted?.research ? "目前沒有可直接閱讀的論文。"
        : "目前沒有展示中的論文。可從垃圾桶還原。";
    }
    const url = researchLibraryUrl(filters);
    history.replaceState(history.state,"",url);
    reset.disabled = url === "/";
  };

  form.addEventListener("submit", event => event.preventDefault());
  fields.get("q").addEventListener("input", applyFilters);
  for (const [field,control] of fields) {
    if (field !== "q") control.addEventListener("change",applyFilters);
  }
  reset.addEventListener("click", () => {
    form.reset();
    applyFilters();
    fields.get("q").focus();
  });
  applyFilters();
  if (view.me) {
    const count = view.trash_count ?? view.trashed?.length ?? 0;
    const trash = get("library-trash");
    get("library-trash-count").textContent = count;
    trash.setAttribute("aria-label", `垃圾桶，${count} 篇論文`);
    trash.title = "垃圾桶";
    trash.hidden = false;
  }
  if (view.restricted?.research) {
    results.before(loginNotice(`${view.restricted.research} 篇已還原的深度研究需私人閱讀權限`));
  }
  const unfinished=studies.filter(study=>study.status==="trace" && !study.research);
  if (unfinished.length) {
    const section=element("section",undefined,"library-unsealed");
    section.append(element("h2","尚未封存的研究"));
    const list=element("ul");
    for (const study of unfinished) {
      const entry=element("li");
      const link=element("a",study.label);
      link.href=researchLibraryUrl(new URLSearchParams(),study.case);
      entry.append(link);
      list.append(entry);
    }
    section.append(list);
    get("research-library").append(section);
  }
  if (!unfinished.length && view.restricted?.unsealed) {
    const section = element("section", undefined, "library-unsealed");
    section.append(element("h2", "尚未封存的研究"),
      loginNotice(`${view.restricted.unsealed} 個研究紀錄需私人閱讀權限`));
    get("research-library").append(section);
  }
  get("research-library").hidden = false;
  get("loading").hidden = true;
}
