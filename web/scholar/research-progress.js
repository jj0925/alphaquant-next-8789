"use strict";

const researchAuc = (value, places=5) => Number.isFinite(value) ? value.toFixed(places) : "—";
const researchDelta = (value, places=5) => Number.isFinite(value) ? (value > 0 ? "+" : "") + value.toFixed(places) : "—";

function progressOfficial(data) {
  const section = element("section", undefined, "progress-section");
  section.append(element("h2", "Kaggle 官方效能"),
                 element("p", "Home Credit 晚交 ROC-AUC。同一競賽的 Private 排序與 Public 對照。", "m-meta"));
  const official = data.official.filter(row => Number.isFinite(row.private));
  if (!official.length) {
    section.append(element("p", "目前沒有可供這個帳號讀取的官方分數。", "m-meta"));
    return section;
  }
  const panel = element("div", undefined, "progress-score-panel");
  const first = official[0];
  const best = official.reduce((a,b) => b.private > a.private ? b : a);
  const headline = element("div", undefined, "progress-best");
  headline.append(element("span", "最高 Private ROC-AUC"), element("strong", researchAuc(best.private)),
                  element("span", best.label + " · #" + best.id),
                  element("p", official.length > 1 ?
                    researchDelta(best.private - first.private) + " AUC，相較於" + first.label : best.method));
  panel.append(headline);
  const graphic = element("div", undefined, "progress-bars");
  graphic.setAttribute("aria-label", "Private ROC-AUC 歷史");
  const minimum = Math.floor(Math.min(...official.map(x=>x.private)) * 1000) / 1000 - .001;
  const maximum = Math.ceil(Math.max(...official.map(x=>x.private)) * 1000) / 1000 + .001;
  for (const record of official) {
    const row = element("div", undefined, "progress-bar-row");
    const start = element("div", undefined, "progress-bar-label");
    start.append(hLink(record.label, record.url || formalPaperHref(record.revision), "progress-link"),
                 element("small", "Public " + researchAuc(record.public) + (record.submitted ?
                   " · " + record.submitted.slice(0, 10).replaceAll("-", "/") : "")));
    const track = element("div", undefined, "progress-bar-track");
    const stroke = element("div");
    stroke.style.width = (100 * (record.private - minimum) / (maximum-minimum)) + "%";
    track.append(stroke);
    row.append(start, track, element("strong", researchAuc(record.private)));
    graphic.append(row);
  }
  const axis = element("p", undefined, "progress-axis");
  axis.append(element("span", minimum.toFixed(3)), element("span", maximum.toFixed(3)));
  graphic.append(axis);
  panel.append(graphic);
  section.append(panel);
  if (best.method) {
    const tech = element("div", undefined, "progress-method");
    tech.append(element("h3", "目前最高分採用的方法"), element("p", best.method),
                hLink(best.revision ? "查看方法與證據" : "閱讀示範母版",
                      best.url || formalPaperHref(best.revision), "progress-link"));
    section.append(tech);
  }
  return section;
}

function progressLocal(data) {
  const section = element("section", undefined, "progress-section");
  section.append(element("h2", "本機對照"),
    element("p", "各列只比較同一實驗內的基線與候選，保留原評估條件。", "m-meta"));
  const grid = element("div", undefined, "progress-local");
  for (const lane of data.lanes) {
    const card = element("section", undefined, "progress-lane");
    card.append(element("h3", lane.title), element("p", lane.caption, "m-meta"));
    for (const item of lane.items) {
      const url = formalPaperHref(item.revision) + (item.claim ? "&claim=" + encodeURIComponent(item.claim) : "");
      const link = hLink(item.label, url, "progress-link");
      const line = element("div", undefined, "progress-result");
      line.append(link, element("strong", researchAuc(item.baseline) + " → " + researchAuc(item.candidate)),
                  element("small", researchDelta(item.candidate - item.baseline, 6)));
      card.append(line);
    }
    grid.append(card);
  }
  section.append(grid);
  if (data.unsubmitted) {
    const item = data.unsubmitted;
    const notice = element("aside", undefined, "progress-stop");
    notice.append(element("span", item.official, "progress-tag"),
                  element("h3", "舊貸逾期殘差 · 停在本機驗證"),
                  element("p", item.method),
                  element("strong", researchAuc(item.baseline, 7) + " → " + researchAuc(item.candidate, 7)),
                  element("p", "作者回報 Δ " + researchDelta(item.delta, 8) + "；95% CI [" +
                          researchDelta(item.ci[0], 8) + ", " + researchDelta(item.ci[1], 8) + "]", "m-meta"),
                  hLink("閱讀停止原因與證據", formalPaperHref(item.revision, true), "progress-link"));
    section.append(notice);
  }
  return section;
}

function progressKnowledge(data) {
  const section = element("section", undefined, "progress-section");
  section.append(element("h2", "研究問題與新認識"),
    element("p", "從作者提出的問題，追到局部證據、後續研究，以及人類接受的知識。", "m-meta"));
  const list = element("div", undefined, "progress-topics");
  for (const thread of data.topics) {
    const entry = element("article", undefined, "progress-topic");
    entry.append(element("h3", thread.title));
    const steps = element("ol");
    for (const item of thread.steps) {
      const step = element("li");
      step.append(element("h4", item.label), element("p", item.finding));
      if (item.supplement) step.append(element("p", "隔離重播 · " + item.supplement.rows.toLocaleString() +
        " 筆開發集 OOF，" + researchAuc(item.supplement.baseline, 8) + " → " +
        researchAuc(item.supplement.candidate, 8) + "。", "m-meta"));
      const tags = element("div", undefined, "progress-tags");
      tags.append(element("span", item.supplement ? "已有隔離重算" : item.verification, "progress-tag"),
                  element("span", item.knowledge_accepted ? "人類已接受此知識" : "此主張尚未准入", "progress-tag"));
      step.append(tags, hLink("閱讀論文與主張",
                             formalPaperHref(item.revision) + "&claim=" + encodeURIComponent(item.claim), "progress-link"));
      steps.append(step);
    }
    entry.append(steps);
    list.append(entry);
  }
  if (!data.topics.length) list.append(element("p", "目前沒有可供這個帳號讀取的精選發現。", "m-meta"));
  section.append(list);
  return section;
}

function renderResearchProgress(container, data) {
  const lead = formalHeading("科研進展", "Home Credit · 追蹤模型表現、新方法與已知限制。");
  const navigation = element("nav", undefined, "progress-nav");
  navigation.setAttribute("aria-label", "科研進展分類");
  const content = element("div", undefined, "progress-content");
  const panels = {performance: () => [progressOfficial(data), progressLocal(data)], knowledge: () => [progressKnowledge(data)]};
  const buttons = new Map();
  const switchTo = (name, update=false) => {
    for (const [key, button] of buttons) {
      button.setAttribute("aria-pressed", key === name ? "true" : "false");
    }
    content.replaceChildren(...panels[name]());
    if (update) history.replaceState(null, "", name === "knowledge" ? "#knowledge" : location.pathname + location.search);
  };
  for (const [key, label] of [["performance","效能演進"],["knowledge","知識演進"]]) {
    const button = exchangeButton(label, () => switchTo(key,true));
    buttons.set(key,button);
    navigation.append(button);
  }
  container.append(lead,navigation,content);
  switchTo(location.hash === "#knowledge" ? "knowledge" : "performance");
}
