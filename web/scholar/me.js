"use strict";

const meLabels = {
  awaiting_review:"待人工覆核", approved:"已核准", limited:"限制使用",
  revision_required:"需修訂", quarantined:"已隔離", archived:"已封存", revoked:"已撤回", rejected:"未通過",
  pass:"已核對", pass_limited:"有限核對", insufficient_evidence:"證據不足", fail:"核對失敗",
  not_executed:"尚未執行", awaiting_scientific_review:"待科學評估",
  undetermined:"未定", pending:"待查", cleared:"已確認", denied:"未授權",
  unverified:"未驗證", supported:"有證據支持", contradicted:"與證據不符",
  hypothesis:"假說", method:"研究方法", result:"作者結果", warning:"風險提醒",
  awaiting_human_validation:"模型審稿待人工核對", incomplete:"執行未完成",
  not_applicable:"不適用", unassessable:"無法評估",
  with_memory:"有 M", without_memory:"無 M",
};

const meDimensions = {
  question_value:"研究問題價值", focus:"問題聚焦", method:"研究方法", depth:"研究深度",
  evidence:"證據品質", knowledge_increment:"知識增量", novelty:"新穎性",
  conclusion:"結論合理性", reproducibility:"可重現性", extension:"可延伸性", delivery:"交付品質",
};
const meReportSections = {
  summary:"摘要", research_type:"研究類型", contribution:"主要貢獻", memory_comparison:"既有知識比較",
  duplication:"重複性", depth:"深度", strengths:"優點", major_defects:"重大缺陷",
  minor_issues:"次要問題", knowledge_increment:"知識增量", revision_requests:"建議修訂",
  retainable_knowledge:"可保留知識", human_review_recommendation:"人工覆核建議",
};

const meReasonLabels = {
  insufficient_evidence:"需補證據", unresolved_material_risk:"有待確認的重大疑點",
  integrity_failure:"證據完整性問題", material_evidence_conflict:"重大證據衝突",
  suspected_fabrication:"來源或數據疑點", protocol_or_leakage:"研究協定或洩漏疑點",
  rights:"使用權問題", untrusted_instructions:"不可信操作指示",
  scope_limited:"限制使用範圍", reviewed:"人工已覆核", human_withdrawal:"撤回授權",
};
const rejectionReasons = {
  credibility_defect:"Layer 1 · 可信度缺陷",
  scientific_argument_insufficient:"Layer 2 · 科學論證不足",
  research_quality_insufficient:"跨層 · 研究品質不足",
  knowledge_value_insufficient:"Layer 3 · 知識價值不足",
};
const knowledgeReasons = {
  missing_traceable_contribution:"未能定位可供後續研究使用的貢獻",
  unsupported_scope:"知識主張的適用範圍缺依據",
  uninterpretable_evidence:"證據無法解讀為可用知識",
};
const meApi = "/api/me/";

function meText(label) { return meLabels[label] || label || "—"; }

async function meRequest(route, options = {}) {
  const response = await reviewFetch(meApi + route, options);
  if (response.ok) return response.json();
  let message;
  if (response.headers.get("content-type")?.includes("application/json")) {
    message = (await response.json()).error;
  }
  throw new Error(message || "無法存取這份私人覆核資料。");
}

function meHeading(title, intro) {
  const heading = element("header", undefined, "me-intro");
  heading.append(element("h1", title));
  if (intro) heading.append(element("p", intro));
  return heading;
}

function meChip(status) {
  return element("span", meText(status), "me-chip me-chip-" + status);
}

function meCard(title, status, level = "h2") {
  const card = element("div", undefined, "me-card");
  const line = element("header", undefined, "me-card-heading");
  line.append(element(level, title));
  if (status) line.append(meChip(status));
  card.append(line);
  return card;
}

function mePair(parent, label, text) {
  if (!text) return;
  const row = element("p", undefined, "me-pair");
  row.append(element("strong", label + "　"), document.createTextNode(text));
  parent.append(row);
}

function meEvidence(unit, source, trigger) {
  const drawer = get("drawer");
  const dialog = get("evidence");
  const heading = element("h2", source.title);
  heading.id = "evidence-heading";
  drawer.replaceChildren(heading);
  mePair(drawer, "來源", source.id + " · " + (source.author || "作者未記錄"));
  for (const ref of unit.evidence) {
    if (ref.kind === "json_pointer") {
      mePair(drawer, ref.file, ref.pointer);
      continue;
    }
    const place = ref.kind === "cell" ? "Notebook 儲存格" : "文字行";
    mePair(drawer, ref.file, place + " " + ref.start + (ref.end === undefined || ref.end === ref.start ? "" : "～" + ref.end));
  }
  if (typeof source.url === "string" && source.url.startsWith("https://www.kaggle.com/")) {
    const link = element("a", "開啟 Kaggle 原文");
    link.href = source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    drawer.append(link);
  } else if (typeof source.url === "string" && /^\/\?case=[A-Za-z0-9_-]+$/.test(source.url)) {
    const link = element("a", "查看原始 Scholar 研究");
    link.href = source.url;
    drawer.append(link);
  }
  get("close-evidence").onclick = () => dialog.close();
  dialog.addEventListener("close", () => trigger.focus(), {once:true});
  dialog.showModal();
}

async function renderMemory(container) {
  const header = meHeading("研究知識庫", "本機覆核可查看候選知識。Scholar 與 E 的正式檢索另有使用權與人工核准限制。");
  const form = element("form", undefined, "me-search");
  const label = element("label", "搜尋方法、資料表或條件");
  const input = element("input");
  input.type = "search";
  input.name = "q";
  input.maxLength = 500;
  input.placeholder = "例如：分期付款、資料洩漏";
  label.append(input);
  const facets = {};
  for (const [key, title] of [["table","資料表"], ["grain","研究粒度"]]) {
    const field = element("label", title);
    const select = element("select");
    select.name = key;
    field.hidden = true;
    field.append(select);
    form.append(field);
    facets[key] = {field, select};
  }
  const button = element("button", "搜尋", "me-button");
  const status = element("p", undefined, "me-muted");
  status.setAttribute("role", "status");
  form.prepend(label);
  form.append(button);
  const summary = element("details", undefined, "me-sources");
  const list = element("div", undefined, "me-grid");
  container.replaceChildren(header, form, status, summary, list);

  async function show(query = "") {
    button.disabled = true;
    try {
      const params = new URLSearchParams({q:query});
      for (const [key, {select}] of Object.entries(facets)) {
        if (select.value) params.set(key, select.value);
      }
      const data = await meRequest("memory?" + params);
      for (const [key, {field, select}] of Object.entries(facets)) {
        const items = data.filters?.[key] || [];
        if (!items.length || select.options.length) continue;
        select.append(new Option("全部",""), ...items.map(value => new Option(value,value)));
        field.hidden = false;
      }
      status.textContent = data.sources.length + " 份人類研究 · " + data.total_hits + " 個" + (query || params.size>1 ? "命中的" : "候選") + "知識單元";
      summary.replaceChildren(element("summary", "查看來源與使用權"));
      const sourceList = element("ul", undefined, "me-source-list");
      for (const source of data.sources) {
        const row = element("li");
        row.append(element("span", source.title), meChip(source.rights));
        sourceList.append(row);
      }
      summary.append(sourceList);
      const sources = new Map(data.sources.map(s => [s.id,s]));
      list.replaceChildren();
      for (const unit of data.units) {
        const source = sources.get(unit.source);
        const card = meCard(meText(unit.kind), unit.disposition);
        card.id = unit.id;
        mePair(card, "研究內容", unit.summary);
        mePair(card, "適用條件", unit.conditions);
        mePair(card, "限制", unit.limitations);
        mePair(card, "標籤", unit.tags.join("、"));
        mePair(card, "資料表", unit.facets?.table?.join("、"));
        mePair(card, "研究粒度", unit.facets?.grain?.join("、"));
        mePair(card, "檢索依據", unit.matched_terms.join("、"));
        mePair(card, "相關單元", unit.relations.map(relation => relation.unit).join("、"));
        const citation = element("button", "查看來源證據", "me-link");
        citation.type = "button";
        citation.addEventListener("click", () => meEvidence(unit, source, citation));
        card.append(element("p", unit.id + " · " + source.id + " · 使用權" + meText(source.rights), "me-muted"), citation);
        list.append(card);
      }
      if (!data.units.length) list.append(element("p", "沒有符合關鍵字的本地候選。"));
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  form.addEventListener("submit", event => {event.preventDefault();show(input.value.trim());});
  await show();
  if(location.hash) get(location.hash.slice(1))?.scrollIntoView();
}

function meReviewForm(container, item, onSaved) {
  const form = element("form", undefined, "me-edit");
  const decision = element("select");
  const reason = element("select");
  const explanation = element("textarea");
  explanation.rows = 3;
  explanation.required = true;
  explanation.maxLength = 1000;
  const operator = humanLoginEnabled ? null : element("input");
  if (operator) {
    operator.type = "password";
    operator.required = true;
    operator.autocomplete = "off";
  }
  const status = element("p");
  status.setAttribute("role", "status");
  const outcomes = ["awaiting_review", "revision_required", "limited", "quarantined", "archived", "approved", "revoked"];
  if (item.model_review.sha256 || item.layer1.integrity_defects.length) outcomes.push("rejected");
  for (const value of outcomes) {
    const option = element("option", meText(value));
    option.value = value;
    decision.append(option);
  }
  decision.value = item.disposition;
  const evidence = element("select");
  evidence.multiple = true;
  const refs = new Set();
  for (const claim of item.claims) {
    refs.add(claim.id);
    claim.author_evidence_links.forEach(link => refs.add(link.evidence));
    claim.layer1.references.forEach(ref => refs.add(ref.ref));
  }
  item.artifacts.forEach(artifact => refs.add(artifact.id));
  for (const id of refs) evidence.append(new Option(id,id));
  const advice = element("textarea");
  advice.rows = 3;
  advice.maxLength = 1000;
  const extra = element("div");
  const basisLabel = element("label","其他知識價值缺陷");
  const basis = element("select");
  basis.append(new Option("選擇與創新性無關的依據",""),
    ...Object.entries(knowledgeReasons).map(([id,label])=>new Option(label,id)));
  basisLabel.append(basis);
  const updateBasis = () => {
    basis.required = decision.value === "rejected" && reason.value === "knowledge_value_insufficient";
    basisLabel.hidden = !basis.required;
  };
  const updateReasons = () => {
    const rejecting = decision.value === "rejected";
    const choices = rejecting ? rejectionReasons : meReasonLabels;
    reason.replaceChildren(...Object.entries(choices).map(([id,label]) => new Option(label,id)));
    extra.hidden = !rejecting;
    advice.required = rejecting;
    evidence.required = rejecting;
    updateBasis();
  };
  const fields = [["處置", decision], ["原因", reason], ["說明", explanation]];
  if (operator) fields.push(["操作者憑證", operator]);
  for (const [text, field] of fields) {
    const label = element("label", text);
    label.append(field);
    form.append(label);
  }
  for (const [labelText, field] of [["具體證據（可複選）", evidence], ["退件修訂建議", advice]]) {
    const label = element("label", labelText);
    label.append(field);
    extra.append(label);
  }
  extra.append(basisLabel,element("p", "低創新性本身不足以退件。請說明是否有可覆核的重大問題及其依據。"));
  form.append(extra);
  decision.addEventListener("change", updateReasons);
  reason.addEventListener("change", updateBasis);
  updateReasons();
  const submit = element("button", "附加覆核決定", "me-button");
  form.append(submit, status);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      const result = await meRequest("decision", {method:"POST",
        headers:{"Content-Type":"application/json", ...(operator ? {"X-Review-Operator":operator.value} : {})},
        body:JSON.stringify({case:item.case, seal:item.seal, prior:item.decision_id,
          outcome:decision.value, reason_code:reason.value, reason:explanation.value.trim(),
          ...(decision.value === "rejected" ? {evidence_ids:[...evidence.selectedOptions].map(o=>o.value),
                                                revision_advice:advice.value.trim(), knowledge_basis:basis.value || null} : {})})});
      if (operator) operator.value = "";
      onSaved(result.review);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  container.append(form);
}

function reviewReturns(cases) {
  const section = element("details", undefined, "me-sources");
  section.id = "review-returns";
  const rejected = cases.filter(item => item.rejection_notice);
  section.append(element("summary", `E 審查退件 · ${rejected.length} 篇`));
  if (!rejected.length) section.append(element("p", "目前沒有正式退件。"));
  const cards = element("div", undefined, "me-grid");
  for (const item of rejected) {
    const card = meCard(item.title, item.disposition);
    const notice = item.rejection_notice;
    mePair(card, "Research ID", notice.research_id);
    mePair(card, "SRP", notice.srp_version + " · " + notice.srp_revision + " · " + notice.revision_sha256);
    mePair(card, rejectionReasons[notice.failure.category], notice.failure.reason);
    mePair(card, "引用", notice.evidence_ids.join("、"));
    mePair(card, "修訂建議", notice.revision_advice);
    const review = element("a", "查看原始論文與退件審查");
    review.href = "/?" + new URLSearchParams({case:item.case, panel:"evaluation"});
    card.append(review);
    cards.append(card);
  }
  if (rejected.length) section.append(cards);
  return section;
}

async function renderEvolution(container) {
  const header = meHeading("研究評估", "查看證據核驗、模型審稿及人工覆核。");
  const box = element("div", undefined, "me-grid");
  const label = element("label", "篩選處置");
  const select = element("select");
  label.className = "me-filter";
  label.append(select);
  container.replaceChildren(header);
  if (humanLoginEnabled && !hasHumanAdmin()) {
    container.append(loginNotice("記錄人工決定須以管理者身分登入。 "));
  }
  const {cases, cross_case} = await meRequest("evolution");
  let returns = reviewReturns(cases);
  container.append(returns, label, box);
  const all = element("option", "全部處置");
  all.value = "";
  select.append(all);
  for (const value of new Set(cases.map(item => item.disposition))) {
    const option = element("option", meText(value));
    option.value = value;
    select.append(option);
  }
  const draw = () => {
    box.replaceChildren();
    for (const item of cases.filter(value => !select.value || value.disposition === select.value)) {
      const card = meCard(item.title, item.disposition);
      const study = element("a", "查看論文與審查");
      study.href = "/?" + new URLSearchParams({case:item.case, panel:"evaluation"});
      mePair(card, "封存核驗", meText(item.layer1.status) + " · " + item.claims.length + " 條主張");
      mePair(card, "模型審稿", meText(item.model_review.status));
      mePair(card, "知識增量", meText(item.layer3.status));
      const review = item.model_review.model_review;
      if (review) {
        const scored = Object.values(review.scores).filter(score => score.status === "scored");
        mePair(card, "評分進度", scored.length + " 個已有模型評分的維度");
        mePair(card, "主要限制", review.report.major_defects.text);
      }
      card.append(study);
      mePair(card, "建議處置", meText(item.suggestion.suggestion));
      if (item.decisions.length) {
        const history = element("details");
        history.append(element("summary", `人工決定紀錄 · ${item.decisions.length} 筆`));
        for (const event of item.decisions) {
          mePair(history, meText(event.outcome), event.reason + " · " + event.created.slice(0, 10));
        }
        card.append(history);
      }
      if (!humanLoginEnabled || hasHumanAdmin()) {
        const edit = element("details");
        edit.append(element("summary", "記錄人工決定"));
        meReviewForm(edit, item, updated => {
          Object.assign(item, updated);
          if (![...select.options].some(option => option.value === item.disposition)) {
            const option = element("option", meText(item.disposition));
            option.value = item.disposition;
            select.append(option);
          }
          const refreshed = reviewReturns(cases);
          refreshed.open = returns.open;
          returns.replaceWith(refreshed);
          returns = refreshed;
          draw();
        });
        card.append(edit);
      }
      box.append(card);
    }
  };
  select.addEventListener("change", draw);
  draw();
  if (cross_case?.pairs.length) {
    const overlap = element("details", undefined, "me-sources");
    overlap.append(element("summary", "跨篇證據比對 · " + cross_case.pairs.length + " 組"));
    overlap.append(element("p", "兩篇可能有相同的資料彙總或附件。研究問題、重複性與知識增量仍待評估。"));
    const list = element("ul", undefined, "me-source-list");
    for (const pair of cross_case.pairs) {
      const row = element("li");
      for (const side of ["left","right"]) {
        const id = pair[side];
        const study = element("a", cases.find(item=>item.case===id)?.title || id);
        study.href = "/?" + new URLSearchParams({case:id, panel:"evaluation"});
        row.append(study, document.createTextNode(side === "left" ? " ／ " : ""));
      }
      const sameFile = pair.shared_evidence.some(fact=>fact.type==="identical_attachment");
      row.append(element("p", sameFile ? "附件位元組相同" : "同範圍聚合結果相符"));
      list.append(row);
    }
    overlap.append(list);
    container.insertBefore(overlap, returns);
  }
  if (location.hash === "#review-returns") {
    returns.open = true;
    returns.scrollIntoView();
  }
}

function renderMeCase(panel, result, view, openEvidence) {
  const recap = meCard("證據與審稿", result.layer1.status);
  mePair(recap, "模型審稿", meText(result.model_review.status));
  mePair(recap, "人工處置", meText(result.disposition));
  mePair(recap, "知識增量", meText(result.layer3.status));
  if(result.layer1.independent_queries_verified){
    mePair(recap, "獨立重算", result.layer1.independent_queries_verified + " 筆聚合與原結果相符");
  }
  mePair(recap, "證據限制", result.layer1.limits.map(limit => ({
    confirmed_cells_missing_from_sealed_index:"E 已核對部分封存索引未列的結果格",
    group_count_not_in_csv:"附件 CSV 未提供各組計數",
    claim_without_evidence_links:"有一條主張缺少直接證據連結",
    denominator_not_in_source_projection:"原查詢只列合格客戶數，完整母體分母由 E 另行重算",
  }[limit.code] || limit.code)).join("；"));
  panel.replaceChildren(recap);
  if (result.reference_evaluation) {
    const pilot = result.reference_evaluation;
    const comparison = meCard("本專案既有研究對照");
    comparison.append(element("p","參考庫限於本專案較早的 Scholar 觀察，供本次 E 評估使用。Kaggle 人類來源另候授權。"));
    for (const [name, arm] of Object.entries(pilot.arms)) {
      mePair(comparison, meText(name), meText(arm.status));
      if (arm.model_review) mePair(comparison, "先例比較", arm.model_review.report.memory_comparison.text);
      for (const query of arm.lookups || []) {
        const details = element("details");
        details.append(element("summary", query.claim + " · " + query.query + " · " + query.hit_count + " 筆"));
        for (const source of query.sources) {
          const line = element("p", source.unit + " · ");
          if (/^\/\?case=[A-Za-z0-9_-]+$/.test(source.url)) {
            const link = element("a",source.title);
            link.href = source.url;
            line.append(link);
          } else {
            line.append(document.createTextNode(source.title));
          }
          details.append(line);
        }
        comparison.append(details);
      }
    }
    for (const row of pilot.comparison.score_changes || []) {
      if (row.difference !== null) mePair(comparison, meDimensions[row.dimension], row.without_memory + " → " + row.with_memory);
    }
    if (pilot.comparison.status === "observed_pair_pending_human_validation") {
      comparison.append(element("p","分數變化與內容差異仍待人工核對，尚未判定 E 審稿是否改善。"));
    }
    panel.append(comparison);
  }
  const review = result.model_review.model_review;
  if (result.rejection_notice) {
    const notice = result.rejection_notice;
    const returned = meCard("退件訊息", "rejected");
    mePair(returned,"Research ID", notice.research_id);
    mePair(returned,"SRP", notice.srp_version + " · " + notice.srp_revision + " · " + notice.revision_sha256);
    mePair(returned,rejectionReasons[notice.failure.category], notice.failure.reason);
    mePair(returned,"證據與引用", notice.evidence_ids.join("、"));
    mePair(returned,"修訂建議", notice.revision_advice);
    if (notice.evaluation.scores) {
      const sealed = element("details");
      sealed.append(element("summary","查看退件時保存的評分與審稿"));
      for (const [key, row] of Object.entries(notice.evaluation.scores)) {
        mePair(sealed,meDimensions[key], (row.score ?? meText(row.status)) + " · " + row.reason);
      }
      for (const [key, row] of Object.entries(notice.evaluation.review_report)) {
        mePair(sealed,meReportSections[key], row.text);
      }
      returned.append(sealed);
    }
    panel.append(returned);
  }
  const past = (result.rejection_history || []).filter(event => event.decision_id !== result.decision_id && event.notice);
  if (past.length) {
    const history = meCard("歷史退件");
    for (const event of past) {
      const details = element("details");
      details.append(element("summary",event.created + " · " + rejectionReasons[event.notice.failure.category]));
      mePair(details,"SRP 版本",event.notice.revision_sha256);
      mePair(details,"原因",event.notice.failure.reason);
      mePair(details,"證據",event.notice.evidence_ids.join("、"));
      mePair(details,"修訂建議",event.notice.revision_advice);
      history.append(details);
    }
    panel.append(history);
  }
  if (review) {
    const appendCitations = (target, refs) => {
      for (const citation of refs) {
        if (citation.type === "memory") {
          const link = element("a", "知識 " + citation.id);
          link.href = "/?view=memory#" + encodeURIComponent(citation.id);
          target.append(link);
        } else {
          const link = element("button", "依據 " + citation.id, "me-link");
          link.type = "button";
          link.addEventListener("click", () => {
            if (citation.type === "paper_section") {
              get("read-tab").click();
              const section = get("chapter-" + citation.id);
              if (section) {
                section.tabIndex = -1;
                section.focus({preventScroll:true});
                section.scrollIntoView();
              }
            } else {
              openEvidence(citation.id, link);
            }
          });
          target.append(link);
        }
      }
    };
    mePair(recap, "模型", result.model_review.model + " · " + meText(result.model_review.arm));
    mePair(recap, "檢索", result.model_review.lookups.length + " 次 · " + result.model_review.retrieved_source_count + " 個來源");
    const profile = meCard("品質評分");
    for (const [dimension, label] of Object.entries(meDimensions)) {
      const entry = review.scores[dimension];
      const row = element("details");
      const score = entry.status === "scored" ? entry.score + " / 3" : meText(entry.status);
      row.append(element("summary", label + " · " + score), element("p", entry.reason));
      mePair(row, "不確定性", entry.uncertainty);
      appendCitations(row,entry.citations);
      profile.append(row);
    }
    panel.append(profile);
    const notes = meCard("審稿意見");
    for (const [id, label] of Object.entries(meReportSections)) {
      const row = element("details");
      row.append(element("summary", label), element("p", review.report[id].text));
      appendCitations(row,review.report[id].citations);
      notes.append(row);
    }
    panel.append(notes);
    if(result.comparison?.status === "observed_pair_pending_human_validation"){
      const comparison = meCard("有 M／無 M 的差異");
      for(const row of result.comparison.score_changes){
        if(row.difference !== null) mePair(comparison, meDimensions[row.dimension], row.without_memory + " → " + row.with_memory);
      }
      mePair(comparison, "仍待人工核對", "分數與主張判定差異需要回到原始證據確認。");
      panel.append(comparison);
    }
  }
  for (const item of result.claims) {
    const claim = view.content.claims.find(record => record.id === item.id);
    const card = meCard(item.id + " · " + (kindNames[item.kind] || item.kind), item.layer1.integrity, "h3");
    if (claim) card.append(element("p", claim.statement));
    mePair(card, "核對", item.layer1.numeric_cells + " 個數值格 · " + item.layer1.references.length + " 個來源");
    const judgment = review?.claims[item.id];
    mePair(card, "科學支持", meText(judgment?.support || item.layer2.support) + (judgment?.grade ? " · "+judgment.grade : ""));
    if(judgment){
      mePair(card, "評語", judgment.reason);
      mePair(card, "不確定性", judgment.uncertainty);
      mePair(card, "未完成或失敗原因", judgment.failure_attribution);
    }
    for (const link of item.author_evidence_links) {
      const button = element("button", "證據 " + link.evidence, "me-link");
      button.type = "button";
      button.addEventListener("click", () => openEvidence(link.evidence, button));
      card.append(button);
    }
    panel.append(card);
  }
}

async function renderMePage(page) {
  const container = get("me-page");
  container.hidden = false;
  get("loading").hidden = true;
  try {
    if (page === "memory") {
      const params = new URLSearchParams(location.search);
      if (params.get("archive") === "1" || (location.hash && !params.has("solution"))) {
        await renderMemory(container);
        const back = element("a", "← 返回人類研究總覽", "me-link");
        back.href = "/?view=memory";
        container.prepend(back);
      } else {
        await renderSolutionCatalog(container);
      }
    } else {
      await renderEvolution(container);
    }
  } catch (error) {
    container.append(element("p", error.message));
  }
}

function enableMeNav(page) {
  const navigation = get("me-nav");
  navigation.hidden = false;
  navigation.querySelector("[data-view='" + page + "']")?.setAttribute("aria-current", "page");
}
