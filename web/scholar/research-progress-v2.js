"use strict";

const h2Auc = (value, precision=5) => Number.isFinite(value) ? value.toFixed(precision) : "—";
const h2Delta = (value, precision=5) => Number.isFinite(value) ? (value > 0 ? "+" : "") + value.toFixed(precision) : "—";
const h2Modes = {exploration:"自由探索", verification:"科研驗證", optimization:"效能突破"};

function h2Node(tag, text, classes) {
  return element(tag, text, classes);
}

function h2Anchor(text, source, className="hp-link") {
  if (!source?.href) return h2Node("span", text);
  return hLink(text, source.href, className);
}

function h2SourceLine(source) {
  const link = h2Anchor(source?.label || "查閱來源", source);
  if (source?.pointer) link.title = source.pointer;
  return link;
}

function h2Title(title, note) {
  const header = h2Node("header", undefined, "hp-section-heading");
  header.append(h2Node("h2", title));
  if (note) header.append(h2Node("p", note));
  return header;
}

function h2ComparisonSeries(lane) {
  const points = [];
  let former;
  for (const change of lane.items) {
    if (!Number.isFinite(change.baseline)) {
      points.push({value:change.candidate, label:change.label, source:change.source, revision:change.revision});
      former=null;
      continue;
    }
    const origin = {value: change.baseline, label: points.length ? "本次對照" : "起始基線",
                    source: change.baseline_source || change.source};
    const linked = former && Math.abs(former.value - change.baseline) < 1e-9 && !former.stopped;
    if (!linked) points.push(origin);
    former = {value: change.candidate, label: change.label, source: change.source,
              linkFrom: points.length - 1, change, revision: change.revision, stopped: change.stopped};
    points.push(former);
  }
  return points;
}

function h2Chart(points, options={}) {
  const panel = h2Node("div", undefined, "hp-plot");
  if (!points.length) {
    panel.append(h2Node("p", "目前沒有這組評估條件下的數值。", "hp-muted"));
    return panel;
  }
  const scroll = h2Node("div", undefined, "hp-chart-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("aria-label", "依研究順序排列的 AUC 圖表，可水平捲動");
  const track = h2Node("div", undefined, "hp-chart-track");
  const frame = h2Node("div", undefined, "hp-chart-frame");
  const surface = h2Node("div", undefined, "hp-plot-area");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("aria-hidden", "true");
  const axis = document.createElementNS(svg.namespaceURI,"svg");
  axis.setAttribute("aria-hidden","true");
  const shape = (tag,attributes,text,destination=svg) => {
    const element = document.createElementNS(svg.namespaceURI,tag);
    for (const [key,value] of Object.entries(attributes)) element.setAttribute(key,value);
    if (text) element.textContent=text;
    destination.append(element);
  };
  const pins = h2Node("div", undefined, "hp-pins");
  const readout = h2Node("div", undefined, "hp-plot-readout");
  readout.setAttribute("aria-live", "polite");
  const labels = h2Node("div", undefined, "hp-plot-labels");
  const hint = h2Node("div", undefined, "hp-plot-legend");
  hint.append(h2Node("span", options.legend || "按研究順序排列"), h2Node("span", "橫向拖曳或滑動 · 點選節點查看佐證"));
  if (Number.isFinite(options.reference)) hint.append(h2Node("span","人類標竿 "+h2Auc(options.reference),"hp-legend-reference"));
  if (points.some(p=>p.change?.delta<0)) hint.append(h2Node("span","紅虛線為負向點估計", "hp-legend-loss"));
  const values = points.map(p=>p.value);
  if (Number.isFinite(options.reference)) values.push(options.reference);
  const spread = Math.max(.0005, Math.max(...values)-Math.min(...values));
  const min = Math.min(...values) - spread*.20;
  const max = Math.max(...values) + spread*.17;
  const place = p => (max-p.value)/(max-min);
  let active = options.active ?? Math.max(0, points.length-1);

  const axisLabels = [];
  const buttons = points.map((point, i) => {
    const control = h2Node("button", undefined, "hp-pin");
    control.type = "button";
    control.setAttribute("aria-label", point.label + "，" + h2Auc(point.value, 8));
    control.title = point.label + " · " + h2Auc(point.value, 8);
    if (point.change?.delta < 0) control.classList.add("hp-pin-loss");
    control.addEventListener("click", () => {
      if (dragged) return;
      select(i);
      if (options.onSelect) options.onSelect(point);
    });
    control.addEventListener("pointerenter",event=>{
      if(!dragged && !drag && event.pointerType==="mouse") {
        select(i);
        options.onSelect?.(point);
      }
    });
    control.addEventListener("keydown",event=>{
      if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
      event.preventDefault();
      const target=event.key==="Home"?0:event.key==="End"?points.length-1:i+(event.key==="ArrowLeft"?-1:1);
      buttons[target]?.focus();
    });
    control.addEventListener("focus",()=>{
      if(!dragged&&control.matches(":focus-visible")){
        select(i);options.onSelect?.(point);
        scroll.scrollLeft=control.offsetLeft-scroll.clientWidth/2;
      }
    });
    pins.append(control);
    const label = h2Node("div", undefined, "hp-axis-label");
    label.append(h2Node("strong", h2Auc(point.value, options.precision || 5)),
      h2Node("span", point.shortLabel || point.label));
    label.title=point.label;
    if (point.change?.reused) label.append(h2Node("small", "重用保留組"));
    label.addEventListener("click",()=>control.click());
    labels.append(label);
    axisLabels.push(label);
    return control;
  });
  surface.append(svg,pins);
  track.append(surface,labels);
  scroll.append(track);
  const axisRail=h2Node("div",undefined,"hp-plot-area hp-chart-axis");
  axisRail.append(axis);
  frame.append(axisRail,scroll);
  panel.append(frame,readout,hint);
  let drag=null,dragged=false,positioned=false;

  scroll.addEventListener("pointerdown",event=>{
    if(event.pointerType!=="mouse" || event.button!==0) return;
    drag={id:event.pointerId,x:event.clientX,left:scroll.scrollLeft};
    dragged=false;
  });
  scroll.addEventListener("pointermove",event=>{
    if(drag?.id!==event.pointerId) return;
    const delta=event.clientX-drag.x;
    if(!dragged && Math.abs(delta)<5) return;
    dragged=true;
    if(!scroll.hasPointerCapture(event.pointerId)) scroll.setPointerCapture(event.pointerId);
    scroll.classList.add("hp-chart-dragging");
    scroll.scrollLeft=drag.left-delta;
  });
  for(const name of ["pointerup","pointercancel","lostpointercapture","pointerleave"]) scroll.addEventListener(name,event=>{
    if(drag?.id!==event.pointerId || (name==="pointerleave"&&scroll.hasPointerCapture(event.pointerId))) return;
    drag=null;
    scroll.classList.remove("hp-chart-dragging");
    window.setTimeout(()=>{if(!drag) dragged=false;},60);
  });
  scroll.addEventListener("click",event=>{
    if(dragged&&event.detail>0) {event.preventDefault();event.stopPropagation();}
  },true);

  function select(i) {
    active = i;
    buttons.forEach((b,j) => b.setAttribute("aria-pressed", String(i === j)));
    const point = points[i];
    const bits = [point.shortLabel||point.label, h2Auc(point.value, options.precision || 5)];
    if (point.change) {
      bits.push("差 " + h2Delta(point.change.delta, 8));
      if (point.change.ci) bits.push("95% CI [" + point.change.ci.map(v=>h2Delta(v, 8)).join(", ") + "]");
      if (point.stopped) bits.push("未送 Kaggle");
      if (point.change.support) bits.push(point.change.support.label);
    }
    if (Number.isFinite(point.alternate)) bits.push("Public " + h2Auc(point.alternate));
    if (point.submission) bits.push("#" + point.submission);
    readout.replaceChildren(h2Node("span", bits.join(" · ")),
        h2Anchor(options.sourceLabel || "查閱來源", point.source));
    if(point.revision)readout.append(hLink("研究配方 ↓","#recipe"));
    axisLabels.forEach((label,j)=>label.classList.toggle("is-selected",j===i));
    if (point.change?.support) readout.append(h2Anchor("原核驗收據", point.change.support));
  }

  function updateVisibleLabels() {
    const left=scroll.scrollLeft, right=left+scroll.clientWidth;
    for (const label of axisLabels) {
      const center=parseFloat(label.style.left);
      const half=label.offsetWidth/2;
      label.classList.toggle("hp-label-offscreen",center-half<left-1 || center+half>right+1);
    }
  }
  scroll.addEventListener("scroll",updateVisibleLabels,{passive:true});

  function draw() {
    if (!surface.isConnected || !scroll.clientWidth) return;
    const stride=options.official?Math.min(112,Math.max(76,Math.floor((scroll.clientWidth-5)/points.length))):135;
    const left=stride/2+2,gutter=left,top=12;
    panel.style.setProperty("--slot",(stride-3)+"px");
    panel.classList.toggle("aq-compact",!!options.official);
    hint.children[1].textContent=scroll.clientWidth<left+gutter+(points.length-1)*stride?"橫向滑動 · 選取節點查看佐證":"選取節點或用方向鍵比較";
    const width=Math.max(scroll.clientWidth,left+gutter+(points.length-1)*stride);
    track.style.width=width+"px";
    const height=surface.clientHeight, right=width-gutter, bottom=height-24;
    const x=i=>points.length===1 ? width/2 : left+i*(right-left)/(points.length-1);
    const y=point=>top+place(point)*(bottom-top);
    svg.setAttribute("viewBox",`0 0 ${width} ${height}`);
    svg.replaceChildren();
    axis.setAttribute("viewBox",`0 0 48 ${height}`);
    axis.replaceChildren();
    for(let i=0;i<5;i++) {
      const position=top+(bottom-top)*i/4;
      shape("line",{x1:left-13,y1:position,x2:right+12,y2:position,class:"hp-grid-mark"});
      shape("text",{x:0,y:position+4,class:"hp-svg-value"},(max-(max-min)*i/4).toFixed(options.reference ? 3 : 5),axis);
    }
    if (Number.isFinite(options.reference)) {
      const position=y({value:options.reference});
      shape("line",{x1:left-13,y1:position,x2:right+12,y2:position,class:"hp-reference-mark"});
      shape("text",{x:left-10,y:position-9,class:"hp-svg-reference"},"2018 冠軍  "+h2Auc(options.reference));
      shape("line",{x1:4,y1:position,x2:37,y2:position,class:"hp-reference-mark"},null,axis);
    }
    if(options.official && points.length>1) {
      const grad=document.createElementNS(svg.namespaceURI,"linearGradient");
      grad.id="aq-wash"; grad.setAttribute("x2","0"); grad.setAttribute("y2","1");
      svg.append(grad);
      shape("stop",{offset:"0%","stop-color":"#8af2c2","stop-opacity":".31"},null,grad);
      shape("stop",{offset:"100%","stop-color":"#8af2c2","stop-opacity":"0"},null,grad);
      shape("polygon",{points:[x(0)+","+height,...points.map((p,i)=>x(i)+","+y(p)),x(points.length-1)+","+height].join(" "),fill:"url(#aq-wash)"});
    }
    points.forEach((point,i)=>{
      buttons[i].style.left=x(i)+"px";
      buttons[i].style.top=y(point)+"px";
      axisLabels[i].style.left=x(i)+"px";
      shape("line",{x1:x(i),y1:y(point),x2:x(i),y2:height,class:"hp-axis-guide"});
      const previous=options.official ? (i ? i-1 : null) : point.linkFrom;
      if (previous == null) return;
      const lose=point.change?.delta<0 || (options.official && point.value<points[previous].value);
      shape("line",{x1:x(previous),y1:y(points[previous]),x2:x(i),y2:y(point),
        class:lose?"hp-series-line hp-series-loss":"hp-series-line"});
    });
    if(!positioned) {
      scroll.scrollLeft=options.official ? x(active)-scroll.clientWidth*.68 : 0;
      positioned=true;
    }
    updateVisibleLabels();
  }
  const observer=new ResizeObserver(draw);
  observer.observe(scroll);
  panel.hpCleanup=()=>observer.disconnect();
  select(active);
  return panel;
}

function h2Trust(research) {
  const status = research.status;
  const line = h2Node("div", undefined, "hp-trust");
  line.append(h2Node("span", "作者研究", "hp-trust-author"));
  if (status.assets_checked) line.append(h2Node("span", "平台核對 " + status.assets_checked + " 件附件", "hp-trust-machine"));
  for (const label of status.verification_types || []) line.append(h2Node("span", label, "hp-trust-machine"));
  if (status.inconsistent) line.append(h2Node("span", "核驗結果有矛盾", "hp-trust-alert"));
  if (status.suggestion) line.append(h2Node("span", status.suggestion, "hp-trust-e"));
  if (status.governance) line.append(h2Node("span", status.governance, "hp-trust-human"));
  if (status.accepted.length) line.append(h2Node("span", "接受 " + status.accepted.length + " 項主張", "hp-trust-human"));
  if (status.scores.length) {
    const labels = status.scores.map(s=>s.title + " " + (s.score ?? "—")).join(" · ");
    line.append(h2Anchor(labels, {href:status.href}));
  }
  return line;
}

function h2Pieces(research) {
  const list = h2Node("div", undefined, "hp-source-list");
  const action = {extend:"作者申報延伸", retain:"作者申報沿用", modify:"作者申報修改",
                  combine:"作者申報組合", replace:"作者申報替換"};
  for (const piece of research.pieces) {
    const link = h2Anchor(piece.title, piece, "hp-piece");
    link.title = (action[piece.action] || "作者關聯") + "：" + piece.detail;
    link.append(h2Node("small", action[piece.action] || "作者關聯"));
    list.append(link);
  }
  return list;
}

function h2Recipe(research, records) {
  const wrapper = h2Node("div", undefined, "hp-recipe");
  if (!research) {
    wrapper.append(h2Node("p","這個官方節點尚未連到可讀的凍結配方。","hp-muted"));
    return wrapper;
  }
  const data = research.recipe;
  wrapper.append(h2Node("h3", data?.name || research.title));
  if (data?.reported) wrapper.append(atlasComposition(data));
  else if (data?.models?.length) {
    const models = data.models;
    const active = models.filter(m=>m.weight>0);
    const tested = models.filter(m=>m.weight===0);
    const haveParent = research.edges.some(e=>e.kind==="配方延續");
    const bars = data.old_count && haveParent && active.length ? [
      {label:"前序" + (data.old_count === 9 ? "九" : data.old_count) + "分支配方", weight:models.slice(0,data.old_count).reduce((sum,m)=>sum+m.weight,0)},
      ...models.slice(data.old_count).filter(m=>m.weight>0)] : active;
    const stacks = h2Node("div", undefined, "hp-recipe-bar");
    stacks.setAttribute("aria-label","凍結模型配方");
    for (const [index,group] of bars.entries()) {
      const cell = h2Node("span", bars.length<=3 ? Math.round(group.weight*100) + "%" : undefined);
      cell.style.flex = group.weight;
      cell.dataset.segment = index % 4;
      cell.title = group.label + " " + (group.weight*100).toFixed(2) + "%";
      stacks.append(cell);
    }
    wrapper.append(stacks);
    if (bars.length <= 3) {
      const key = h2Node("div", undefined, "hp-recipe-key");
      for (const group of bars) key.append(h2Node("span", group.label));
      wrapper.append(key);
    }
    if (tested.length) wrapper.append(h2Node("p", "有試驗，未納入此配方 · " + tested.map(m=>m.label).join("、"), "hp-muted"));
    const expanded = h2Node("div", undefined, "hp-source-list");
    for (const model of models) expanded.append(h2Node("span", model.label + " " + (model.weight*100).toFixed(2) + "%", "hp-model"));
    expanded.append(h2SourceLine(data.source));
    wrapper.append(demoDisclosure("核對各分支權重", expanded));
  }
  if (research.text.idea) wrapper.append(h2Node("p", research.text.idea.text, "hp-method-question"),h2SourceLine(research.text.idea.source));
  for (const edge of research.edges.filter(e=>e.kind==="配方延續")) {
    const previous = records.get(edge.id);
    const trace = h2Node("div", undefined, "hp-method-parent");
    trace.append(h2Node("span", "沿用已鎖定的前序配方"), h2Anchor(previous?.recipe?.name || edge.title, edge));
    if (previous?.recipe?.diagnostic) {
      const metrics = previous.recipe.diagnostic.values;
      const gains = metrics["drop_in_5fold_mean_auc_after_removal"];
      if (Number.isFinite(gains) && Number.isFinite(previous.recipe.tabm_auc)) {
        trace.append(h2Node("p", "TabM 單模 " + h2Auc(previous.recipe.tabm_auc) +
          "，加入融合後開發五折平均 " + h2Delta(gains, 7) + "。"),
          h2SourceLine({...previous.recipe.source,pointer:previous.recipe.diagnostic.pointer}));
      }
    }
    if (previous?.pieces?.length) trace.append(h2Pieces(previous));
    wrapper.append(trace);
  }
  if (research.pieces.length) wrapper.append(h2Node("p","人類方法來源與作者申報的變動","hp-small"), h2Pieces(research));
  if (research.claims.length) wrapper.append(h2Anchor("查閱作者主張與原始證據", research));
  wrapper.append(h2Trust(research));
  return wrapper;
}

function h2ActivityDetail(research) {
  const panel = h2Node("article", undefined, "hp-activity-detail");
  panel.append(h2Node("h3", research.title), h2Trust(research));
  const contrast = research.contrasts.find(row=>row.variant==="W90") || research.contrasts[0];
  if (contrast) {
    const study = h2Node("section", undefined, "hp-contrast");
    study.append(h2Node("h4", contrast.variant.slice(1) + " 天" +
      (contrast.variant.startsWith("D") ? "半衰期" : "窗口") + " · 作者回報的開發 OOF 增量"));
    const values = h2Node("div", undefined, "hp-contrast-values");
    contrast.values.forEach((value,index)=>{
      const cell=h2Node("div");
      cell.append(h2Node("span",index ? "移除全期還款行為" : "保留全期還款行為"),
                  h2Node("strong",h2Delta(value,8)));
      values.append(cell);
    });
    study.append(values,h2SourceLine({...contrast.source,label:"查閱作者的配對彙總"}));
    panel.append(study);
  }
  const text = h2Node("ol", undefined, "hp-trail");
  for (const [id,label] of [["idea","想法"],["action","行動"],["finding","成果"],["meaning","認識變化"]]) {
    const value = research.text[id] || (id === "finding" ? research.text.outcome : null);
    if (!value?.text) continue;
    if (id === "finding" && contrast) continue;
    const row = h2Node("li");
    row.append(h2Node("span",label),h2Node("p",value.text),h2SourceLine(value.source));
    text.append(row);
  }
  panel.append(text);
  if (research.edges.length) {
    const path = h2Node("div", undefined, "hp-edge-list");
    for (const edge of research.edges) {
      const row = h2Node("div");
      row.append(h2Node("span", edge.kind), h2Anchor(edge.title, edge));
      path.append(row);
    }
    panel.append(path);
  }
  if (research.official_note) panel.append(h2Anchor(research.official_note, {href:research.status.href}));
  if (research.supplement) {
    const result = research.supplement;
    panel.append(h2Node("p", result.scope + " · " + result.rows.toLocaleString() + " 筆 · " +
      h2Auc(result.baseline,8) + " → " + h2Auc(result.candidate,8), "hp-proof"));
  }
  const links = h2Node("div", undefined, "hp-claim-links");
  for (const claim of research.claims) {
    const row = h2Node("div");
    row.append(h2Anchor(claim.title,claim.source),
      h2Node("small", claim.state + (claim.accepted ? " · 已接受" : " · 未准入")));
    links.append(row);
  }
  if (links.childNodes.length) panel.append(demoDisclosure("主張及證據狀態", links));
  if (research.text.open) {
    const open = h2Node("div", undefined, "hp-open");
    open.append(h2Node("h4","作者留下的限制與未解處"), h2Node("p",research.text.open.text),
      h2SourceLine(research.text.open.source));
    panel.append(open);
  }
  panel.append(h2Anchor("閱讀完整研究", research));
  return panel;
}

function h2Research(data,names) {
  const area = h2Node("section", undefined, "hp-section");
  area.append(h2Title("想法如何變成研究", "研究問題、實驗與知識變化，沿來源展開。"));
  const filters = h2Node("div", undefined, "hp-switches");
  const layout = h2Node("div", undefined, "hp-activity");
  const index = h2Node("div", undefined, "hp-activity-index");
  const detail = h2Node("div", undefined, "hp-selected");
  layout.append(index,detail); area.append(filters,layout);
  let limit = 6;
  let mode = "";
  let active = [...data.research].reverse().find(r=>r.edges.some(e=>e.kind==="作者提出修正"))?.id ||
    data.research.at(-1)?.id;
  const select = value => { active=value; update(); };
  function update() {
    index.replaceChildren();
    const visible = [...data.research].reverse().filter(r=>!mode||r.mode===mode);
    const chosen = visible.find(r=>r.id===active) || visible[0];
    const items = visible.slice(0,limit);
    if (chosen && !items.includes(chosen)) items.push(chosen);
    for (const item of items) {
      const b = h2Node("button", undefined, "hp-activity-choice");
      b.type="button";
      b.setAttribute("aria-pressed", String(item===chosen));
      b.append(h2Node("small", h2Modes[item.mode] || "科研活動"),h2Node("span", names.get(item.id)||item.title));
      b.title=item.title;
      b.addEventListener("click", () => { select(item.id); index.querySelector('[aria-pressed="true"]')?.focus(); });
      index.append(b);
    }
    if (visible.length>limit) {
      const more = exchangeButton("查看更多研究", () => { limit+=6; update(); });
      more.classList.add("hp-more");
      index.append(more);
    }
    detail.replaceChildren(chosen ? h2ActivityDetail(chosen) : h2Node("p","目前沒有相符的研究。","hp-muted"));
  }
  for (const [value,label] of [["","所有研究"],...Object.entries(h2Modes)]) {
    const b = exchangeButton(label, () => {
      mode=value; limit=6;
      for (const button of filters.children) button.setAttribute("aria-pressed",String(button===b));
      update();
    });
    b.setAttribute("aria-pressed",String(!value)); filters.append(b);
  }
  update();
  return area;
}

function renderResearchProgressV2(container, data, evolution) {
  const root = h2Node("div", undefined, "hp-root");
  const challenge = data.challenge;
  const scope = data.official["home-credit-default-risk"] || [];
  const official = scope.filter(row=>Number.isFinite(row.private));
  const lead=atlasHeading(data,official,evolution);
  root.append(lead);
  const records = new Map(data.research.map(row=>[row.id,row]));
  const shortNames=new Map((evolution?.nodes||[]).filter(node=>node.annotation?.label)
    .map(node=>[node.id,node.annotation.label]));
  const notes=new Map((evolution?.nodes||[]).filter(n=>n.annotation).map(n=>[n.id,n.annotation]));
  const chartPoint=point=>{
    const title=records.get(point.revision)?.title || point.label;
    const phrase=String(point.label||"").split(/[：:；;，,。]/)[0].trim();
    return {...point,label:title,shortLabel:shortNames.get(point.revision) || phrase || title};
  };
  const best = official.reduce((champion,row)=>!champion||row.private>champion.private?row:champion,null);
  const stage = h2Node("section",undefined,"hp-stage");
  const metric = h2Node("div",undefined,"hp-stage-summary");
  const tour=atlasTour(data,evolution,official,best);
  if(tour)lead.append(tour);
  stage.id="scores";
  metric.append(h2Node("h2","最佳成績  /  Kaggle Private AUC"));
  if (best) {
    const bestLink=h2Anchor(shortNames.get(best.revision) || chartPoint(best).shortLabel,best);
    bestLink.title=records.get(best.revision)?.title || best.label;
    metric.append(h2Node("strong",h2Auc(best.private),"hp-big-score"),bestLink);
    const facts = h2Node("dl",undefined,"hp-facts");
    for (const [k,v] of [["平台起點",h2Auc(official[0].private)],["較起點",h2Delta(best.private-official[0].private)],
                        ["人類冠軍",h2Auc(challenge.champion)],[(best.private>challenge.champion?"超越標竿":"距標竿"),h2Auc(
                          challenge.champion == null ? null : Math.abs(challenge.champion-best.private))]]) {
      const block = h2Node("div");
      block.append(h2Node("dt",k),h2Node("dd",v));
      facts.append(block);
    }
    const model = records.get(best.revision);
    const recipe = model?.recipe;
    if (recipe?.old_count && model.edges.some(edge=>edge.kind==="配方延續")) {
      const prior = recipe.models.slice(0,recipe.old_count).reduce((sum,row)=>sum+row.weight,0);
      const additions = recipe.models.slice(recipe.old_count).filter(row=>row.weight>0);
      if (additions.length===1) metric.append(h2Node("p",Math.round(prior*100) + "% 前序融合 ＋ " +
        Math.round(additions[0].weight*100) + "% " + additions[0].label, "hp-quick-recipe"));
    }
    metric.append(facts,h2Anchor("閱讀冠軍解法 ↗",challenge));
    if(model)metric.append(h2Anchor("查閱官方收據 ↗",best.source||best));
  } else metric.append(h2Node("p","目前尚無可展示的官方 Private 分數。"));
  const diagram = h2Node("div",undefined,"hp-stage-diagram");
  const tabs = h2Node("div",undefined,"hp-switches hp-chart-switches");
  const shown = h2Node("div");
  const chartLanes = [
    {title:"官方 Private", points:official.map(r=>({value:r.private,label:r.label,
       alternate:r.public,source:r.source||r,revision:r.revision,submission:r.id})),
     options:{reference:challenge.champion, official:true, active:best ? official.indexOf(best) : 0}},
    ...data.comparisons.map(lane=>({title:lane.label, points:h2ComparisonSeries(lane),
      options:{legend:lane.protocol,precision:7}}))];
  const bestDetail=h2Node("div");
  const title=h2Title("解讀模型配方","選取圖上的實驗點，對照當次模型、研究方法與證據。");
  const displayRecipe = (point) => {
    const chosen=records.get(point?.revision);
    const content=h2Recipe(chosen,records);
    const note=notes.get(point?.revision);
    if(note?.summary)content.querySelector("h3")?.after(h2Node("p",note.summary,"aq-method"));
    if (!chosen && point?.source?.href) content.append(h2Anchor("查閱方案與來源",point.source));
    bestDetail.replaceChildren(content);
    title.querySelector("h2").textContent=point?.revision && point.revision===best?.revision?"最佳模型如何形成":"本次研究的配方與證據";
  };
  let chart;
  function display(which) {
    for (const button of tabs.children) button.setAttribute("aria-pressed",String(Number(button.dataset.index)===which));
    chart?.hpCleanup?.();
    const lane=chartLanes[which];
    chart=h2Chart(lane.points.map(chartPoint),{...lane.options,onSelect:displayRecipe});
    displayRecipe(lane.points[lane.options.active ?? lane.points.length-1]);
    shown.replaceChildren(chart);
  }
  chartLanes.forEach((lane,index)=>{
    const button = exchangeButton(lane.title,()=>display(index));
    button.dataset.index=index; tabs.append(button);
  });
  diagram.append(tabs,shown); stage.append(metric,diagram); root.append(stage); display(0);
  const formation = h2Node("section",undefined,"hp-section");
  formation.id="recipe";
  formation.append(title,bestDetail);
  if(evolution?.nodes.length)root.append(atlasPaths(evolution));
  const stopped = data.comparisons.flatMap(l=>l.items).filter(x=>x.kind==="holdout"&&x.stopped);
  if (stopped.length) {
    const last=stopped.at(-1);
    const box=h2Node("aside",undefined,"hp-stop");
    box.append(h2Node("strong",(shortNames.get(last.revision)||last.label||"另一項實驗")+" · 候選停在本機，未送件"),h2Node("span",
      (last.reused?"重用 Holdout ":"Holdout ") + h2Delta(last.delta,8) + (last.ci?.[0]<=0 && last.ci?.[1]>=0 ? "，95% CI 跨零" : "")),
      h2Anchor("查看候選與停止規則", last.source));
    root.append(box);
  }
  const studies=h2Research(data,shortNames);
  studies.id="studies";
  root.append(formation,studies);
  container.append(root);
  if(new URLSearchParams(location.search).get("tour")==="1")tour?.querySelector(".aq-tour-open")?.click();
}
