"use strict";

const get = (id) => document.getElementById(id);
const element = (tag, content, className) => {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
};
const kindNames = {observation:"資料觀察", inference:"研究推論", hypothesis:"待驗證假說"};

function format(value) {
  if (value === null || value === undefined) return "—";
  return typeof value === "number" ? new Intl.NumberFormat("zh-TW",{maximumFractionDigits:12}).format(value) : String(value);
}

function detail(label,payload) {
  const box=element("details");
  box.append(element("summary",label), element("pre",JSON.stringify(payload,null,2)));
  return box;
}

function resultTable(data,cells) {
  const viewport=element("div",undefined,"grid-wrap");
  viewport.tabIndex=0;
  viewport.setAttribute("aria-label","可捲動的查詢回傳表");
  const table=element("table");
  const header=table.createTHead().insertRow();
  data.columns.forEach(column => {
    const th=element("th",column);
    th.scope="col";
    header.append(th);
  });
  const body=table.createTBody();
  data.rows.forEach((row,i) => {
    const tr=body.insertRow();
    if(cells.some(cell=>cell.row===i)) tr.className="matched";
    row.forEach(value=>tr.append(element("td",format(value))));
  });
  viewport.append(table);
  return viewport;
}

function render(view) {
  const {content,evidence}=view;
  const is12=["srp.v0.2.2","srp.v0.2.3","srp.v0.2.4","srp.v0.2.5"].includes(view.version);
  if(is12 && !content) {showTraceOnly(view); return;}
  if(is12) document.body.classList.add("slice12");
  const refs=new Map(content.references.map(x=>[x.id,x]));
  const claims=new Map(content.claims.map(x=>[x.id,x]));
  const dialog=get("evidence");
  let trigger=null;
  let limitsId=0;

  function showReference(id,container,cells) {
    const reference=refs.get(id);
    const item=evidence.references[id];
    if (!reference || !item) return;
    const block=element("section",undefined,"ref");
    block.append(element("h3",reference.label));
    if(!view.version) block.append(element("p",item.snapshot+" · 事件 "+item.event,"note"));
    if (Array.isArray(item.data.rows)) {
      if(item.data.grain) block.append(element("p","結果粒度："+item.data.grain,"note"));
      if(item.data.truncated) block.append(element("p","此回傳已截斷。","note"));
      if(view.version) {
        const raw=element("details");
        raw.append(element("summary","查看原始查詢結果表"),resultTable(item.data,cells));
        block.append(raw);
      } else {
        block.append(resultTable(item.data,cells));
      }
      if(cells.length) block.append(element("p","著色列包含主張引用的結果格。","note"));
    } else {
      block.append(element("p","此來源為研究資源或字典查閱。","note"));
      if(item.data.entries?.length) {
        for(const entry of item.data.entries) if(entry.description) block.append(element("p",entry.description));
      }
    }
    block.append(detail("查詢參數與來源定位",{來源:item.source,快照:item.snapshot,事件:item.event,參數:item.request}));
    if(Array.isArray(item.data.rows)) {
      block.append(detail("查看未四捨五入的回傳",{欄位:item.data.columns,結果:item.data.rows,核對格:cells}));
    }
    container.append(block);
  }

  function openEvidence(id,button) {
    trigger=button;
    const drawer=get("drawer");
    drawer.replaceChildren();
    const claim=claims.get(id);
    const item=evidence.evidence?.[id];
    if(item || (claim && claim.links?.length)) {
      const entries=item ? [{evidence:id}] : claim.links;
      const heading=element("h2",item?.name || claim.statement);
      heading.id="evidence-heading";
      drawer.append(element("p",item?(({metadata:"資源證據",experiment:"開發集實驗證據"})[item.type] || "資料查詢證據"):kindNames[claim.kind],"eyebrow"),heading);
      for(const l of entries) {
        const ev=evidence.evidence[l.evidence];
        if(!item) drawer.append(element("h3",ev.name));
        if(l.relation) drawer.append(element("p",relationNames[l.relation] || l.relation,"soft-chip"));
        drawer.append(element("p",ev.question),element("p",ev.observation),element("p",ev.limitation,"note"));
        const cells=evidence.verified_cells.filter(c=>(item || c.claim_id===id) && c.ref_id===ev.ref);
        const raw=element("details");
        raw.append(element("summary","技術詳情與原始來源"));
        showReference(ev.ref,raw,cells);
        raw.append(detail("Evidence 身分與結果雜湊",{id:ev.id,...ev.source,session:view.session}));
        drawer.append(raw);
      }
    } else if (claim) {
      drawer.append(element("p",kindNames[claim.kind] || claim.kind,"eyebrow"));
      const heading=element("h2",claim.statement);
      heading.id="evidence-heading";
      drawer.append(heading);
      if (!claim.refs.length) drawer.append(element("p","此主張尚無附上的來源。","note"));
      const matched=evidence.verified_cells.filter(cell=>cell.claim_id===id);
      if(matched.length) drawer.append(element("p",matched.length+" 個數字結果格已核對。研究推論仍待科學審查。","note"));
      claim.refs.forEach(ref=>showReference(ref,drawer,matched.filter(cell=>cell.ref_id===ref)));
    } else {
      const heading=element("h2",refs.get(id).label);
      heading.id="evidence-heading";
      drawer.append(heading);
      showReference(id,drawer,[]);
    }
    dialog.showModal();
    dialog.scrollTop=0;
    get("close-evidence").focus();
  }

  function paragraph(value) {
    const p=element("p");
    let last=0;
    for (const match of value.matchAll(/\[([CRE][1-9][0-9]*)\]/g)) {
      const id=match[1];
      p.append(document.createTextNode(value.slice(last,match.index)));
      if (claims.has(id)||refs.has(id)||evidence.evidence?.[id]) {
        const evidenceName=evidence.evidence?.[id]?.name ||
          evidence.evidence?.[claims.get(id)?.links?.[0]?.evidence]?.name;
        const button=element("button",evidenceName || (claims.has(id)?"證據 "+id.slice(1):"來源 "+id.slice(1)),"cite");
        button.type="button";
        button.setAttribute("aria-haspopup","dialog");
        button.addEventListener("click",()=>openEvidence(id,button));
        p.append(button);
      } else {
        p.append(document.createTextNode(match[0]));
      }
      last=match.index+match[0].length;
    }
    p.append(document.createTextNode(value.slice(last)));
    return p;
  }

  get("title").textContent=content.title;
  get("question").textContent=content.overview.positioning.question;
  get("summary").textContent=content.contribution.summary;
  get("tag").textContent=content.contribution.primary;
  get("edition").textContent="第 "+view.revision+" 版";
  get("metadata").replaceChildren(element("span","待科學審查","badge"),
                                  element("span","平台驗證通過"),element("span","尚未發布"),element("span",view.snapshot+" 探索組"));
  document.title=content.title+" · 研究手記";
  view.sections.forEach(([id,label],i)=>{
    const section=element("section");
    section.id="chapter-"+id;
    const heading=element("h2",label);
    heading.id="heading-"+id;
    section.setAttribute("aria-labelledby",heading.id);
    section.append(heading,...content.arm[id].map(line=>{
      const artifactKey=line.match(/^\[(A[1-9][0-9]*)\]$/);
      const embedded=artifactKey && view.artifacts?.find(a=>a.local_id===artifactKey[1]);
      if(embedded) return inlineDeepArtifact(embedded);
      const marker=line.match(/^\[(V[1-9][0-9]*)\]$/);
      const visual=marker && evidence.visuals?.[marker[1]];
      if(visual) {
        const ev=evidence.evidence[visual.evidence];
        return visual.format==="table_chart.v1" ? makeDeepVisual(visual,ev,openEvidence) :
          makeVisual(visual,ev,evidence.references[ev.ref].data,openEvidence);
      }
      const pipeTable=view.version && line.indexOf("\n\n|");
      if(pipeTable>0 && /^\|.*?\|\r?\n\|[-: |]+\|/u.test(line.slice(pipeTable+2))) {
        const panel=element("div");
        const raw=element("details");
        raw.append(element("summary","查看作者附表原文"),element("pre",line.slice(pipeTable+2)));
        panel.append(paragraph(line.slice(0,pipeTable)),raw);
        return panel;
      }
      return paragraph(line);
    }));
    get("paper").append(section);
    const link=element("a");
    link.href="#"+section.id;
    if(is12) link.textContent=label;
    else link.append(element("span",String(i+1).padStart(2,"0")), document.createTextNode(label));
    get("toc").append(link);
  });
  if(view.version) {
    renderOverview(content);
    if(view.artifacts.length) {
      const shelf=artifactsPanel(view.artifacts,view,openEvidence);
      get("paper").append(shelf);
      if(is12){
        const route=element("a","科研產物");
        route.href="#study-artifacts";
        get("toc").append(route);
      }
    }
  }
  get("close-evidence").addEventListener("click",()=>dialog.close());
  dialog.addEventListener("close",()=>trigger?.focus({preventScroll:true}));

  const trace=get("trace");
  if(is12) {
    document.querySelector(".hero").append(slice12Overview(view));
    slice12Trace(view);
  } else {
  trace.append(element("h2","研究怎麼形成"),element("p","從 Scholar 的可見選擇、查詢回覆到草稿修復。"));
  const timeline=element("ol",undefined,"timeline");
  view.timeline.forEach(event=>{
    const entry=element("li");
    if(event.kind==="decision") {
      entry.append(element("h3","Scholar 的判斷"),element("p",event.decision));
    } else if (event.kind==="tool") {
      const name={query:"查詢探索資料",field:"查閱欄位字典",table:"查閱資料表",gaps:"查閱欄位缺口"}[event.tool] || event.tool;
      entry.append(element("h3",name),element("p","回覆事件 "+event.event+(event.error?" · 呼叫失敗":" · 結果已記錄"),"description"));
      entry.append(detail("操作參數",event.detail));
    } else {
      entry.append(element("h3",event.accepted?"提交已封存":"提交受阻，草稿已保留"));
      entry.append(element("p","提交嘗試 "+event.attempt,"description"));
      for (const error of event.issues) {
        entry.append(element("p",error.message,"attention"),element("p",error.advice,"description"));
      }
      if (event.limits.length) {
        const box=element("details");
        const id="limits-"+(++limitsId);
        box.id=id;
        box.append(element("summary","查看這次草稿的研究限制"),...event.limits.map(line=>element("p",line)));
        entry.append(box);
      }
    }
    timeline.append(entry);
  });
  trace.append(timeline,detail("版本與工程紀錄",{研究:view.research,會話:view.session,提交:view.submission,
    內容摘要:view.hash,配置模型:view.model,配置推理等級:view.effort,傳輸:view.transport}));
  if(view.inspector) trace.prepend(promptInspector(view.inspector));
  }
  const relation = get("knowledge-connection");
  if (content.human_knowledge) renderKnowledge(relation, content.human_knowledge, openEvidence, view.artifacts || [], view.timeline || []);
  const panel=get("me-case-panel");
  const evaluation=get("me-case-tab");
  const switchTab=(name)=>{
    get("reading").hidden=name!=="reading";
    relation.hidden = name !== "reading" || !content.human_knowledge;
    trace.hidden=name!=="trace";
    panel.hidden=name!=="evaluation";
    get("read-tab").setAttribute("aria-pressed",name==="reading");
    get("trace-tab").setAttribute("aria-pressed",name==="trace");
    evaluation.setAttribute("aria-pressed",name==="evaluation");
  };
  get("read-tab").addEventListener("click",()=>switchTab("reading"));
  get("trace-tab").addEventListener("click",()=>switchTab("trace"));
  if(view.me && view.case && view.has_e_review !== false){
    evaluation.hidden=false;
    let pending;
    const showEvaluation=()=>{
      switchTab("evaluation");
      if(!pending){
        panel.textContent="正在讀取審查資料…";
        pending=meRequest("case?"+new URLSearchParams({case:view.case}))
          .then(result=>renderMeCase(panel,result,view,openEvidence))
          .catch(error=>{panel.textContent=error.message;pending=null;});
      }
    };
    evaluation.addEventListener("click",showEvaluation);
    if(new URLSearchParams(location.search).get("panel")==="evaluation") showEvaluation();
  }
  get("publication").hidden=false;
  get("loading").hidden=true;
}

async function boot() {
  try {
    const fragment=location.hash.slice(1);
    if (/^[A-Za-z0-9_-]{32}$/.test(fragment)) {
      sessionStorage.setItem(legacyKey,fragment);
      history.replaceState(null,"",location.pathname+location.search);
    }
    await initHumanLogin();
    if (humanCookieMode) {
      await renderFormalPage();
      return;
    }
    const response = await reviewFetch("/api/revision"+location.search);
    if (!response.ok && humanLoginEnabled && response.status === 403) {
      enableMeNav("scholar");
      get("loading").replaceChildren(loginNotice(humanRole ? "這份研究需由管理者開放私人閱讀。" : "請使用具有私人閱讀權限的帳號登入。"));
      return;
    }
    if (!response.ok) throw new Error("目前無法取得此研究。請確認閱讀權限。");
    const view=await response.json();
    if(view.me) {
      const requested=new URLSearchParams(location.search).get("view");
      const legacyReview = requested === "review" || requested === "rejected";
      const page = legacyReview ? "evolution"
        : ["memory","evolution","trash"].includes(requested) ? requested : "scholar";
      if (legacyReview) {
        history.replaceState(history.state, "", "/?view=evolution" + (requested === "rejected" ? "#review-returns" : ""));
      }
      enableMeNav(page);
      if (page === "trash") {
        renderResearchTrash(view);
        void mountExchange("trash");
        return;
      }
      if(page!=="scholar"){
        await renderMePage(page);
        if (page === "evolution") void mountExchange("queue");
        return;
      }
    }
    if (view.library) {
      if (view.matrix_only) {
        renderResearchLibrary(view);
        if (view.me) void mountExchange("library");
        return;
      }
      showResearchLibraryBack();
    } else if (view.studies) {
      renderStudyNavigation(view.studies,view.case);
    }
    if(view.matrix_only) {
      get("loading").textContent="選擇已完成的研究紀錄以閱讀論文與查證過程。";
      return;
    }
    render(view);
  } catch(error) {
    get("loading").textContent=error.message;
  }
}
boot();
