"use strict";

const demoStatus = {adopted:"已採用", mixed:"部分採用", comparison:"保留對照", limited:"驗證有限"};

function demoDisclosure(title, contents) {
  const node = element("details", undefined, "demo-details");
  node.append(element("summary", title), contents);
  return node;
}

function demoResource(demo, resource) {
  const item = element("li", undefined, "demo-resource");
  item.append(element("strong", resource.title), element("p", resource.summary, "m-meta"));
  if (resource.upstream.length) {
    const names = demo.resources.filter(r => resource.upstream.includes(r.id)).map(r => r.title);
    item.append(element("small", "依賴 " + names.join("、")));
  }
  if (resource.available) {
    const download = element("button", "下載授權資源", "demo-download");
    download.type = "button";
    download.addEventListener("click", async () => {
      const suffix = new URLSearchParams({id:demo.id, revision:demo.revision, resource:resource.id});
      download.disabled = true;
      try {
        const response = await reviewFetch("/api/me/demonstration/resource?" + suffix);
        if (!response.ok) throw new Error("資源目前無法取得。");
        const filename = response.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1];
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = filename || resource.id;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch {
        download.textContent = "無法下載，請重試";
      } finally {
        download.disabled = false;
      }
    });
    item.append(download);
  } else if (resource.access === "operator") {
    item.append(element("span", "限本機授權", "demo-pill"));
  }
  return item;
}

async function renderAdmittedMemory(container, solution) {
  const list=await reviewFetch("/api/h/research/records");
  if(!list.ok)return;
  const {admitted}=await list.json();
  const items=admitted.filter(item=>!item.engineering_sample);
  const section=element("section",undefined,"m-demo aq-memory");
  section.id="findings";
  const heading=element("h2","經獨立評估及人工准入的研究知識");
  const count=element("p","正在核對可閱讀的研究…","m-meta");
  count.setAttribute("role","status");
  const query=element("input");
  query.type="search";
  query.setAttribute("aria-label","搜尋已准入主張");
  query.placeholder="搜尋研究標題、主張或限制";
  const shelf=element("div");
  section.append(heading,count,query,shelf);
  container.append(section);
  const groups=[];
  let unavailable=0;
  // Keep permission checks at the original endpoint; bound concurrent reads.
  async function read(item){
    try {
      const res=await reviewFetch("/api/h/research/record?"+new URLSearchParams({id:item.id}));
      if(!res.ok)throw new Error();
      const record=await res.json(),paper=record.srp;
      if(record.state!=="admitted"||!paper.solutions.some(ref=>ref.solution_id===solution.ref.solution_id &&
        ref.solution_revision===solution.ref.revision))return;
      const claims=paper.claims.filter(c=>record.decision?.knowledge?.includes(c.id));
      if(claims.length)return {item,record,claims};
    }catch{unavailable++;}
  }
  for(let i=0;i<items.length;i+=3){
    if(!container.isConnected)return;
    groups.push(...(await Promise.all(items.slice(i,i+3).map(read))).filter(Boolean));
  }
  function show(){
    const term=query.value.toLocaleLowerCase().trim();
    let total=0;
    shelf.replaceChildren();
    for(const {item,record,claims} of groups){
      const visible=claims.filter(c=>[item.title,c.title,c.statement,c.scope,c.limits].join(" ").toLocaleLowerCase().includes(term));
      if(!visible.length)continue;
      total+=visible.length;
      const group=element("div");
      group.append(researchModeBadge(record),stateBadge(record.state));
      for(const c of visible){
        const row=element("div",undefined,"aq-finding");
        const link=mLink(c.title||c.statement,formalPaperHref(item.id)+"&claim="+encodeURIComponent(c.id),"aq-claim");
        row.append(link);
        if(c.title&&c.statement!==c.title)row.append(element("p",c.statement));
        if(c.scope)row.append(element("p",c.scope,"m-meta"));
        if(c.limits)row.append(element("p","適用限制 · "+c.limits,"m-meta"));
        row.append(element("small",c.id+"  /  點選主張查閱證據","m-meta"));
        group.append(row);
      }
      const block=demoDisclosure(item.title+"  ·  "+visible.length+" 項",group);
      block.open=!!term;
      shelf.append(block);
    }
    count.textContent=shelf.children.length+" 篇研究　／　"+total+" 項主張"+(unavailable?"　另有 "+unavailable+" 篇未能讀取":"");
  }
  query.addEventListener("input",show);show();
}

function renderDemonstration(demo, solution) {
  const section = element("section", undefined, "m-demo");
  section.setAttribute("aria-label", "AI 示範研究母版");
  const head = element("header", undefined, "demo-head");
  head.append(element("p", "AI 示範研究母版", "m-meta"), element("h2", demo.title),
              element("p", demo.revision + " · " + demo.review, "m-meta"), element("p", demo.summary));
  const scores = element("div", undefined, "demo-scores");
  for (const metric of demo.metrics) {
    const card = element("div", undefined, "demo-score");
    card.append(element("span", metric.label, "m-meta"),
                element("strong", metric.value == null ? "—" : Number(metric.value).toFixed(6)),
                element("small", metric.note || (metric.rows ? metric.rows.toLocaleString("zh-TW") + " 筆 · ROC-AUC" : "不同評估範圍")));
    scores.append(card);
  }
  const comparisons = element("div", undefined, "demo-comparisons");
  for (const item of demo.pieces) {
    const piece = solution.pieces.find(p => p.id === item.piece);
    const row = element("article", undefined, "demo-piece");
    const title = element("h3");
    title.append(mLink(piece.id + " " + piece.title, mViewHref(solution.ref, piece.id)));
    const state = element("span", demoStatus[item.status], "demo-pill");
    state.dataset.state = item.status;
    row.append(title, state, element("p", item.summary));
    comparisons.append(row);
  }
  const resources = element("ul", undefined, "demo-resource-list");
  resources.append(...demo.resources.map(r => demoResource(demo, r)));
  const limits = element("ul", undefined, "demo-limits");
  limits.append(...demo.limits.map(item => element("li", item)));
  section.append(head, scores, demoDisclosure("查看十三塊拼圖的實作與證據", comparisons),
                 demoDisclosure("繼承資源與重算依賴", resources), demoDisclosure("評估範圍、成本與限制", limits));
  return section;
}
