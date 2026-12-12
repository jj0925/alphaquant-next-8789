"use strict";

const mLibrary = "/?view=memory";
const mArchive = mLibrary + "&archive=1";
const mRelationNames = {input:"輸入", optional:"可搭配", validation:"驗證條件"};
const mOriginNames = {champion:"冠軍原始紀錄", reference:"補充實作", official:"官方榜單"};

function mViewHref(ref, piece) {
  const params = new URLSearchParams({view:"memory", solution:ref.solution_id, revision:ref.revision});
  if (piece) params.set("piece", piece);
  return "/?" + params;
}

function mLink(label, href, css) {
  const link = element("a", label, css);
  link.href = href;
  return link;
}

function mGroup(pieces) {
  const groups = new Map();
  for (const piece of pieces) {
    if (!groups.has(piece.stage_id)) groups.set(piece.stage_id, []);
    groups.get(piece.stage_id).push(piece);
  }
  return groups;
}

function mStage(stage, css) {
  const item = element("section", undefined, css);
  item.dataset.theme = stage.theme;
  return item;
}

function mNumber(result) {
  return Number(result.value).toFixed(5);
}

function mExternal(source, label = source.label) {
  const link = mLink(label, source.url, "m-source-link");
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function mThumbnail(solution) {
  const figure = element("div", undefined, "m-atlas");
  figure.setAttribute("aria-hidden", "true");
  const groups = mGroup(solution.pieces);
  const band = element("div", undefined, "m-atlas-lanes");
  for (const stage of solution.stages) {
    const lane = mStage(stage, "m-atlas-lane");
    const pieces = groups.get(stage.id) || [];
    const cells = element("div", undefined, "m-atlas-cells");
    pieces.forEach(piece => cells.append(element("span", piece.id)));
    lane.append(element("p", stage.short_title || stage.title), cells);
    band.append(lane);
  }
  figure.append(band);
  const shared = groups.get(null);
  if (shared?.length) {
    figure.append(element("p", shared.map(piece => piece.id).join("、") + " 貫穿各階段", "m-atlas-shared"));
  }
  return figure;
}

function mCard(solution) {
  const link = mLink(undefined, mViewHref(solution.ref), "m-solution-card");
  link.setAttribute("aria-label", "閱讀 " + solution.title + " 研究解析");
  const body = element("div", undefined, "m-card-body");
  body.append(element("p", solution.competition + " · " + solution.year, "m-meta"),
              element("h2", solution.title),
              element("p", solution.summary, "m-card-summary"));
  if (solution.result) {
    const score = element("div", undefined, "m-card-score");
    const rank = solution.result.rank ? "第 " + solution.result.rank + " 名" : solution.result.label;
    score.append(element("span", rank, "m-rank"), element("strong", mNumber(solution.result), "m-value"),
                 element("span", solution.result.metric, "m-meta"));
    body.append(score);
  }
  body.append(element("span", "閱讀研究解析 →", "m-card-action"));
  link.append(body, mThumbnail(solution));
  return link;
}

function mCatalogIndex(container, catalog) {
  const header = element("header", undefined, "m-head");
  const heading = element("h1", "研究知識庫");
  const versions = element("div", "M v" + catalog.m_version, "m-version");
  header.append(heading, versions);
  const results = element("section", undefined, "m-curated");
  results.setAttribute("aria-label", "人類研究");
  const grid = element("div", undefined, "m-card-grid");
  grid.append(...catalog.solutions.map(mCard));
  results.append(element("h2", "人類研究"), grid);
  if (!catalog.solutions.length) results.append(element("p", "目前沒有收錄的人類方案。", "m-meta"));
  const archive = mLink("查看封存候選知識", mArchive, "m-archive");
  container.replaceChildren(header, results, archive);
}

function mBreadcrumb(solution, piece) {
  const nav = element("nav", undefined, "m-breadcrumb");
  nav.setAttribute("aria-label", "研究知識路徑");
  nav.append(mLink("人類研究", mLibrary));
  if (piece) {
    nav.append(mLink(solution.title, mViewHref(solution.ref)), element("span", piece.id + " " + piece.title));
  } else {
    nav.append(element("span", solution.title));
  }
  nav.lastElementChild.setAttribute("aria-current", "page");
  return nav;
}

function mResults(solution, sources) {
  const outcomes = element("section", undefined, "m-outcomes");
  outcomes.setAttribute("aria-label", "方案成績");
  for (const result of solution.results) {
    const block = element("div", undefined, "m-outcome");
    const caption = result.rank ? result.label + " · 第 " + result.rank + " 名" : result.label;
    block.append(element("span", caption, "m-meta"), element("strong", mNumber(result), "m-value"),
                 mExternal(sources.get(result.evidence), result.scope === "competition_submission" ? "官方榜列" : "作者報告"));
    outcomes.append(block);
  }
  return outcomes;
}

function mArchitecture(solution) {
  const graph = element("section", undefined, "m-architecture");
  graph.setAttribute("aria-label", "知識架構");
  const pieces = new Map(solution.pieces.map(piece => [piece.id, piece]));
  const groups = mGroup(solution.pieces);
  const allCards = new Map();

  function pieceLink(piece, theme) {
    const link = mLink(undefined, mViewHref(solution.ref, piece.id), "m-piece");
    link.dataset.theme = theme;
    link.append(element("span", piece.id, "m-piece-id"), element("strong", piece.title));
    const upstream = ["input", "optional"].map(kind => {
      const ids = solution.edges.filter(edge => edge.to === piece.id && edge.kind === kind).map(edge => edge.from);
      return ids.length ? mRelationNames[kind] + " " + ids.join("、") : "";
    }).filter(Boolean);
    if (upstream.length) link.append(element("span", upstream.join(" · "), "m-node-context"));
    allCards.set(piece.id, link);
    return link;
  }

  const heading = element("div", undefined, "m-architecture-head");
  heading.append(element("h2", "知識架構"), element("p", solution.pieces.length + " 塊拼圖", "m-meta"));
  graph.append(heading);
  const shared = groups.get(null);
  if (shared?.length) {
    const band = element("div", undefined, "m-shared");
    const heading = element("div", undefined, "m-shared-label");
    heading.append(element("h3", "跨階段規範"), element("p", "適用條件隨相連的拼圖一起查閱。", "m-meta"));
    band.append(heading, ...shared.map(piece => pieceLink(piece, "shared")));
    graph.append(band);
  }
  const stages = element("div", undefined, "m-stage-grid");
  for (const stage of solution.stages) {
    const lane = mStage(stage, "m-lane");
    const laneHead = element("header", undefined, "m-lane-head");
    const nodes = element("div", undefined, "m-lane-pieces");
    laneHead.append(element("h3", stage.title), element("p", stage.summary, "m-meta"));
    nodes.append(...(groups.get(stage.id) || []).map(piece => pieceLink(piece, stage.theme)));
    lane.append(laneHead, nodes);
    stages.append(lane);
  }
  graph.append(stages);

  function highlight(id) {
    const connections = solution.edges.filter(edge => edge.from === id || edge.to === id);
    const related = new Set(connections.map(edge => edge.from === id ? edge.to : edge.from));
    for (const [other, link] of allCards) link.classList.toggle("m-related", related.has(other));
  }
  for (const [id, link] of allCards) {
    link.addEventListener("mouseenter", () => highlight(id));
    link.addEventListener("mouseleave", () => highlight(document.activeElement === link ? id : null));
    link.addEventListener("focus", () => highlight(id));
    link.addEventListener("blur", () => highlight(null));
    const connected = solution.edges.filter(edge => edge.from === id || edge.to === id);
    const labels = connected.map(edge => {
      const related = edge.from === id ? edge.to : edge.from;
      return related + " " + pieces.get(related).title;
    });
    if (labels.length) link.title = "相關拼圖 " + [...new Set(labels)].join("、");
  }
  return graph;
}

function mSolutionPage(container, solution, sources) {
  const header = element("header", undefined, "m-solution-head");
  const title = element("div", undefined, "m-title");
  title.append(element("p", solution.competition + " · " + solution.year, "m-meta"),
               element("h1", solution.title),
               element("p", solution.analysis, "m-lead"));
  header.append(title);
  if (solution.results.length) header.append(mResults(solution, sources));
  const notes = element("section", undefined, "m-notes");
  notes.append(element("h2", "已知流程與缺件"), element("p", solution.limitation));
  notes.append(element("p", solution.authors.join("、"), "m-meta"));
  const originals = solution.sources.filter(source => ["champion","official"].includes(source.kind));
  if (originals.length) {
    const links = element("div", undefined, "m-note-links");
    links.append(...originals.map(source => mExternal(source)));
    notes.append(links);
  }
  container.replaceChildren(mBreadcrumb(solution), header, mArchitecture(solution), notes);
}

function mLists(heading, values) {
  const block = element("div", undefined, "m-list");
  const list = element("ul");
  list.append(...values.map(value => element("li", value)));
  block.append(element("h3", heading), list);
  return block;
}

function mPieceCard(title, value, origin) {
  const card = element("section", undefined, "m-origin");
  card.dataset.origin = origin;
  card.append(element("h2", title));
  if (Array.isArray(value)) {
    const list = element("ol");
    list.append(...value.map(step => element("li", step)));
    card.append(list);
  } else {
    card.append(element("p", value));
  }
  return card;
}

function mRelated(solution, piece) {
  const linksById = new Map(solution.pieces.map(item => [item.id, item]));
  const section = element("section", undefined, "m-related-panel");
  section.append(element("h2", "相連拼圖"));
  for (const [direction, otherKey, label] of [["to","from","上游與條件"],["from","to","下游用途"]]) {
    const links = solution.edges.filter(edge => edge[direction] === piece.id);
    if (!links.length) continue;
    const group = element("div", undefined, "m-related-group");
    group.append(element("h3", label));
    for (const edge of links) {
      const related = linksById.get(edge[otherKey]);
      const link = mLink(related.id + " " + related.title, mViewHref(solution.ref, related.id));
      const row = element("div", undefined, "m-related-row");
      row.append(link, element("small", mRelationNames[edge.kind]));
      group.append(row);
    }
    section.append(group);
  }
  return section;
}

function mPiecePage(container, solution, piece, sources) {
  const stage = solution.stages.find(lane => lane.id === piece.stage_id);
  const title = element("header", undefined, "m-piece-head");
  title.append(element("p", piece.id + " · " + (stage?.title || "跨階段規範"), "m-meta"),
               element("h1", piece.title), element("p", piece.summary, "m-lead"));
  const layout = element("div", undefined, "m-detail-grid");
  const main = element("div", undefined, "m-detail-main");
  const flow = element("section", undefined, "m-method");
  const steps = element("ol", undefined, "m-flow");
  steps.append(...piece.flow.map(step => element("li", step)));
  const io = element("div", undefined, "m-io");
  io.append(mLists("輸入", piece.inputs), mLists("輸出", piece.outputs));
  flow.append(element("h2", "方法流程"), steps, io);
  if (piece.formula) flow.append(element("p", piece.formula, "m-formula"));
  const origins = element("div", undefined, "m-origins");
  origins.append(mPieceCard("冠軍原始方法", piece.original, "champion"),
                 mPieceCard("參考實作", piece.reference, "reference"),
                 mPieceCard("AlphaQuant 重建方案", piece.reconstruction, "reconstruction"));
  main.append(flow, origins);
  const side = element("aside", undefined, "m-detail-side");
  const evidence = element("section", undefined, "m-evidence");
  evidence.append(element("h2", "研究結果與限制"));
  for (const entry of piece.evidence) {
    const item = element("div", undefined, "m-evidence-item");
    item.id = entry.id;
    item.append(element("h3", entry.label), element("p", entry.statement),
                mExternal(sources.get(entry.source), "查看證據"));
    evidence.append(item);
  }
  evidence.append(element("p", piece.limitation, "m-gap"));
  const references = element("section", undefined, "m-references");
  references.append(element("h2", "來源"));
  for (const sourceId of piece.sources) {
    const source = sources.get(sourceId);
    const row = element("div", undefined, "m-reference");
    row.append(element("span", mOriginNames[source.kind] || "研究來源", "m-meta"),
               mExternal(source), element("p", source.locator, "m-meta"));
    references.append(row);
  }
  side.append(evidence, mRelated(solution, piece), references);
  layout.append(main, side);
  container.replaceChildren(mBreadcrumb(solution, piece), title, layout);
}

async function readSolutionCatalog(route) {
  const response = await fetch("/api/me/" + route, {cache:"no-store"});
  if (!response.ok) throw new Error("目前無法讀取此知識庫或方案版本。");
  return response.json();
}

async function renderSolutionCatalog(container) {
  container.classList.add("m-catalog");
  const params = new URLSearchParams(location.search);
  const id = params.get("solution");
  if (!id) {
    mCatalogIndex(container, await readSolutionCatalog("solutions"));
    document.title = "研究知識庫 · AlphaQuant";
    return;
  }
  const revision = params.get("revision") || "";
  const solution = await readSolutionCatalog("solution?" + new URLSearchParams({id, revision}));
  const sources = new Map(solution.sources.map(source => [source.id, source]));
  const pieceId = params.get("piece");
  if (pieceId) {
    const piece = solution.pieces.find(item => item.id === pieceId);
    if (!piece) {
      container.replaceChildren(mBreadcrumb(solution), element("p", "此拼圖不在所選的方案版本。"),
                                mLink("返回方案架構", mViewHref(solution.ref), "m-source-link"));
      return;
    }
    mPiecePage(container, solution, piece, sources);
    document.title = piece.title + " · " + solution.title;
  } else {
    mSolutionPage(container, solution, sources);
    try {
      const response = await reviewFetch("/api/me/demonstrations?" + new URLSearchParams({id, revision}));
      if (response.ok) {
        const demos = await response.json();
        const parts=demos.map(demo => renderDemonstration(demo, solution));
        if(parts.length)parts[0].id="mother";
        const index=element("nav",undefined,"aq-memory-nav");
        index.setAttribute("aria-label","研究知識章節");
        if(parts.length)index.append(mLink("查看 AI 示範母版 ↓","#mother"));
        if(humanRole)index.append(mLink("已准入主張 ↓","#findings"));
        container.querySelector(".m-solution-head")?.after(index);
        container.append(...parts);
        if (humanRole) await renderAdmittedMemory(container, solution);
      }
    } catch {
      container.append(element("p", "示範母版暫時無法讀取。", "m-meta"));
    }
    document.title = solution.title + " · 研究知識庫";
  }
}
