"use strict";

const knowledgeActions = {keep:"保留",modify:"調整",replace:"替換",combine:"組合",add:"新增"};
const knowledgeOrigins = {original:"原作者方法",reference:"其他研究參考",reconstruction:"平台重建"};
const knowledgeArtifacts = {code:"特徵程式",model:"模型",experiment:"試驗收據"};

function knowledgeLink(ref, label, piece) {
  const params = new URLSearchParams({view:"memory",solution:ref.solution_id,revision:ref.solution_revision});
  if (piece) params.set("piece",piece);
  const link = element("a",label);
  link.href = "/?" + params;
  return link;
}

function knowledgeHeading(parent, label, text) {
  parent.append(element("p",label,"knowledge-step-label"),element("h3",text));
}

function featureText(feature) {
  return typeof feature === "string" ? feature : feature.numerator + " ÷ " + feature.denominator;
}

function knowledgeColumn(name) {
  const [operation, field] = name.split(":",2);
  if (!field) return name === "count" ? "筆數" : name;
  const labels = {distinct:"不重複",avg:"平均",sum:"總和",max:"最大",min:"最小"};
  return labels[operation] ? `${labels[operation]} · ${field}` : name;
}

function knowledgeComparison(result, trial, catalog) {
  const block = element("div",undefined,"knowledge-comparison");
  if (trial?.features && catalog?.baseline?.features) {
    const original = new Set(catalog.baseline.features);
    const added = trial.features.filter(feature=>!original.has(feature));
    const removed = catalog.baseline.features.filter(feature=>!trial.features.includes(feature));
    const details = element("details",undefined,"knowledge-details knowledge-model-fields");
    const title = added.length ? "新增 " + added.map(featureText).join("、") : "基準欄位組";
    const visibleTitle = title.length > 88 ? `新增 ${added.length} 個欄位` : title;
    block.append(element("p",visibleTitle,"knowledge-model-title"));
    details.append(element("summary","查看候選欄位"),
      element("p",trial.features.map(featureText).join("、")));
    if (removed.length) details.append(element("p","移除的基準欄位 · " + removed.join("、")));
    block.append(details);
  }
  const delta = result.delta;
  const direction = delta > 0 ? "高於基準" : delta < 0 ? "低於基準" : "與基準相同";
  block.append(element("p",direction + " " + Math.abs(delta).toFixed(6),"knowledge-delta"));
  for (const [kind,value] of result.rows) {
    const label = kind === "baseline" ? "平台基準" : "本次候選";
    const row = element("div",undefined,"knowledge-score-row");
    const quantity = element("meter",undefined,kind === "baseline" ? "knowledge-baseline" : "knowledge-candidate");
    quantity.min = 0;
    quantity.max = 1;
    quantity.value = value;
    quantity.setAttribute("aria-label",label + " ROC-AUC");
    row.append(element("span",label),quantity,element("strong",value.toFixed(6)));
    block.append(row);
  }
  const devSize = result.rows[0][2];
  const candidate = result.comparison.candidate_settings;
  const algorithm = {gradient_boosting:"梯度提升",random_forest:"隨機森林"}[candidate.algorithm] || candidate.algorithm;
  block.append(element("p",`ROC-AUC · 同一開發切分 · ${format(devSize)} 筆驗證樣本`,"knowledge-scope"),
    element("p",`候選採用${algorithm}，${candidate.rounds} 輪、最多 ${candidate.leaves} 葉。`,"knowledge-scope"));
  const baseline = result.comparison.baseline_settings;
  if (({gbdt:"gradient_boosting",rf:"random_forest"}[baseline.algorithm] !== candidate.algorithm)
      || baseline.rounds !== candidate.rounds || baseline.leaves !== candidate.leaves) {
    block.append(element("p","模型設定也有變動，差值反映整組配置。","knowledge-scope"));
  }
  return block;
}

function knowledgeResult(result, openEvidence, artifacts, trials, catalog) {
  const card = element("div",undefined,"knowledge-result");
  if (result.kind === "fit_candidate") {
    card.append(knowledgeComparison(result,trials.get(result.event),catalog));
  } else {
    card.append(element("p","探索組 · 聚合查證","knowledge-scope"),resultTable({...result, columns:result.columns.map(knowledgeColumn)},[]));
    if (result.more_rows) card.append(element("p","此處節錄前五列。完整結果見證據。","knowledge-scope"));
  }
  const actions = element("div",undefined,"knowledge-result-links");
  for (const [index,id] of result.evidence.entries()) {
    const show = element("button",index === 0 ? "查閱證據" : "其他證據", "knowledge-evidence");
    show.type = "button";
    show.addEventListener("click",()=>openEvidence(id,show));
    actions.append(show);
  }
  for (const artifact of artifacts.filter(a=>a.event===result.event && knowledgeArtifacts[a.kind])) {
    const link = element("a",knowledgeArtifacts[artifact.kind]);
    link.href = "#artifact-" + artifact.id;
    actions.append(link);
  }
  card.append(actions);
  return card;
}

function renderKnowledge(section, record, openEvidence, artifacts, timeline) {
  const top = element("header",undefined,"knowledge-header");
  const heading = element("h2","人類知識關聯");
  heading.id = "knowledge-heading";
  top.append(heading);
  const totalUsed = new Set(record.reads.filter(item=>item.applied).map(item=>JSON.stringify(item.ref))).size;
  const uniqueRead = new Set(record.reads.map(item=>JSON.stringify(item.ref))).size;
  top.append(element("p",`${record.solutions.length} 個母方案 · 閱讀 ${uniqueRead} 塊拼圖 · 運用 ${totalUsed} 塊`));
  const origin = element("div",undefined,"knowledge-origins");
  knowledgeHeading(origin,"知識來源","這篇研究從哪裡來");
  const solutions = element("div",undefined,"knowledge-grid");
  for (const solution of record.solutions) {
    const card = element("div",undefined,"knowledge-parent");
    card.append(knowledgeLink(solution.ref,solution.title),
      element("span",`版本 ${solution.ref.solution_revision}`,"knowledge-version"));
    if (solution.limitation) {
      const detail = element("details",undefined,"knowledge-details");
      detail.append(element("summary","查看原方案的證據限制"),element("p",solution.limitation));
      card.append(detail);
    }
    solutions.append(card);
  }
  origin.append(solutions);
  const changes = element("div",undefined,"knowledge-changes");
  knowledgeHeading(changes,"實際改動","承接哪些方法");
  const cards = element("div",undefined,"knowledge-grid");
  for (const change of record.changes) {
    const card = element("div",undefined,"knowledge-change");
    const links = element("div",undefined,"knowledge-pieces");
    for (const piece of change.pieces) {
      links.append(knowledgeLink(piece.ref,piece.title,piece.ref.piece_id));
    }
    card.append(element("span",knowledgeActions[change.action],"knowledge-action"),links,
      element("p",change.method,"knowledge-method"));
    const detail = element("details",undefined,"knowledge-details");
    detail.append(element("summary","查看原方法與改動理由"));
    for (const piece of change.pieces) {
      const source = element("p");
      source.append(element("strong",piece.title + " · " + knowledgeOrigins[piece.origin]),
        document.createTextNode("　" + (Array.isArray(piece.before) ? piece.before.join(" ") : piece.before)));
      detail.append(source);
      if (piece.limitation) detail.append(element("p",piece.limitation,"knowledge-scope"));
    }
    detail.append(element("p",change.reason));
    card.append(detail);
    cards.append(card);
  }
  changes.append(cards);
  const outcomes = element("div",undefined,"knowledge-outcomes");
  knowledgeHeading(outcomes,"研究成果","本次新增了什麼");
  outcomes.append(element("p",record.increment,"knowledge-increment"));
  if (record.results.length) {
    const results = element("div",undefined,"knowledge-grid");
    const trials = new Map(timeline.filter(item=>item.tool==="fit_candidate").map(item=>[item.event,item.detail]));
    const catalog = timeline.find(item=>item.tool==="experiment_catalog" && item.data?.baseline)?.data;
    record.results.forEach(item=>results.append(knowledgeResult(item,openEvidence,artifacts,trials,catalog)));
    outcomes.append(results);
  } else {
    outcomes.append(element("p","本篇尚未提供與改動相連的實測結果。","knowledge-scope"));
  }
  const reads = element("details",undefined,"knowledge-details knowledge-reads");
  reads.append(element("summary","閱讀紀錄"));
  const list = element("ul");
  for (const item of record.reads) {
    const line = element("li");
    line.append(knowledgeLink(item.ref,item.title,item.ref.piece_id),
      document.createTextNode(` · 版本 ${item.ref.piece_revision} · ${item.applied ? "已運用" : "已閱讀"}`));
    list.append(line);
  }
  reads.append(list);
  section.replaceChildren(top,origin,changes,outcomes,reads);
  section.hidden = false;
}

