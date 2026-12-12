"use strict";

// Reading aids only. Facts, access and status come from the current reader's projections.
function atlasHeading(data, official, evolution) {
  const head=element("header",undefined,"aq-lead");
  const intro=element("div");
  intro.append(element("p",data.challenge.title,"aq-kicker"),element("h1","科研進展"),
    element("p","從貸款申請預測違約風險。ROC-AUC 越高，模型越能把高風險申請排在前面。","aq-deck"));
  const stats=element("dl",undefined,"aq-counts");
  const values=[["可讀研究",data.research.length,"#studies"],
    ["官方成績",official.length,"#scores"]];
  if(evolution) values.push(["產物重用",evolution.edges.filter(e=>e.confirmedUse).length,"#paths"]);
  for(const [label,count,url] of values){
    const pair=element("div"), term=element("dt");
    term.append(hLink(label,url));
    pair.append(term,element("dd",String(count)));stats.append(pair);
  }
  head.append(intro,stats);
  return head;
}

// Select an evidence-backed path, not the sequence of leaderboard scores.
function atlasPaths(graph) {
  const root=element("section",undefined,"aq-paths");
  root.id="paths";
  const nodes=new Map(graph.nodes.map(n=>[n.id,n]));
  const edges=graph.edges.filter(e=>e.dependency&&nodes.has(e.from)&&nodes.has(e.to));
  const incoming=new Map();
  for(const edge of edges){
    if(!incoming.has(edge.to)) incoming.set(edge.to,[]);
    incoming.get(edge.to).push(edge);
  }
  const trace=(start,usage)=>{
    const path=[],seen=new Set([start]);
    while(start){
      const candidates=(incoming.get(start)||[]).filter(e=>(!usage||e.confirmedUse)&&!seen.has(e.from));
      const chosen=candidates.sort((a,b)=>Number(b.confirmedUse)-Number(a.confirmedUse)||String(nodes.get(b.from).at).localeCompare(String(nodes.get(a.from).at)))[0];
      if(!chosen)break;
      path.unshift(chosen);start=chosen.from;seen.add(start);
    }
    return path;
  };
  const direct=edges.filter(e=>e.confirmedUse).map(e=>trace(e.to,true)).sort((a,b)=>b.length-a.length)[0];
  const paths=[];
  const lineage=trace(graph.best,false);
  if(lineage.length)paths.push(["最佳成果",lineage]);
  if(direct?.length)paths.push(["預測重用",direct]);
  const top=element("div",undefined,"aq-path-top");
  const buttons=element("div",undefined,"hp-switches");
  top.append(element("h2","研究如何接力"),buttons,hLink("探索完整圖譜 ↗","/?view=research-evolution"));
  root.append(top);
  const track=element("div",undefined,"aq-relay"),note=element("p",undefined,"aq-path-note");
  root.append(track,note);
  const readable=n=>n.annotation?.label||n.title.split(/[，：。]/)[0];
  function render(i) {
    [...buttons.children].forEach((btn,k)=>btn.setAttribute("aria-pressed",String(k===i)));
    track.replaceChildren();
    if(!paths.length){note.textContent="尚無可確認的上游方法或產物承接，可在圖譜查閱獨立研究。";return;}
    const path=paths[i][1].slice(-3),start=nodes.get(path[0].from);
    const stop=n=>{
      const card=hLink("",n.href,"aq-stop");
      card.title=n.title;
      card.append(element("small",h2Modes[n.mode]||"研究"),element("strong",readable(n)),
        element("span",n.annotation?.action||n.narrative?.finding?.text||n.subject));
      if(n.official)card.append(element("b",h2Auc(n.official.private)+"  Private"));
      track.append(card);
    };
    stop(start);
    for(const e of path){
      const d=e.details.find(t=>t.kind==="reuse")||e.details.find(t=>t.caption)||e.details[0];
      const link=hLink("","/?view=research-evolution&from="+encodeURIComponent(e.from)+"&to="+encodeURIComponent(e.to),"aq-bridge");
      const weight=d.visual?.type==="blend" ? d.visual.parts[0].weight+"% " : "";
      link.append(element("span",weight+(e.confirmedUse?"重用預測":d.caption||d.label)),element("i"),element("small","查閱證據"));
      link.title=d.caption||d.summary;
      link.setAttribute("aria-label",readable(nodes.get(e.from))+" 到 "+readable(nodes.get(e.to))+" 的證據");
      track.append(link);stop(nodes.get(e.to));
    }
    note.textContent=(paths[i][1].length>3?"僅列最近三段。":"")+"此處選取一條有證據的路徑。分數屬於完整模型，不能單獨歸因於某一項改動。";
  }
  paths.forEach(([label],i)=>buttons.append(exchangeButton(label,()=>render(i))));
  render(0);
  return root;
}

function atlasFamily(member){
  const key=member.id.replace(/^w[0-9]+:/,"").split("_")[0];
  return new Map([["xgb","XGBoost"],["lgb","LightGBM"],["lgbc","LightGBM"],["resc","LightGBM ＋ 神經網路初值"],["cat","CatBoost"],["tabm","TabM"],["mlp","MLP"],["dae","DAE"]]).get(key)||member.label;
}

function atlasComposition(data){
  const area=element("div",undefined,"aq-composition");
  const rows=data.models.filter(m=>m.weight>0).sort((a,b)=>b.weight-a.weight);
  area.append(element("p","作者附件中，候選與凍結配方的成員及權重相符。下列為歸一化權重，表示混合比例。","hp-muted"));
  const families=new Map();
  for (const member of rows){
    const family=atlasFamily(member);
    families.set(family,(families.get(family)||0)+member.weight);
  }
  const summary=element("div",undefined,"aq-families");
  for(const [name,weight] of [...families].sort((a,b)=>b[1]-a[1])){
    const family=element("div");
    const bar=element("i");
    bar.style.setProperty("--weight",100*weight+"%");
    family.append(element("span",name),element("strong",(100*weight).toFixed(2)+"%"),bar);
    summary.append(family);
  }
  const bars=element("div",undefined,"aq-bars");
  for(const model of rows){
    const row=element("div"),bar=element("span"),ink=element("i");
    ink.style.width=(model.weight*100)+"%";
    bar.append(ink);
    row.append(element("span",model.label),bar,element("b",(model.weight*100).toFixed(2)+"%"));
    bars.append(row);
  }
  area.append(summary,demoDisclosure("核對 "+rows.length+" 個成員的個別權重",bars),h2SourceLine(data.source));return area;
}

function atlasOfficial(record) {
  const checks=[...(record.evaluation?.checks||[]),...(record.supplemental_checks||[])];
  const seen=new Set(), box=element("div",undefined,"aq-official");
  for (const check of checks) {
    const score=check.official;
    if(check.kind!=="kaggle"||check.status!=="confirmed"||!score?.id||!Number.isFinite(score.private)||seen.has(score.id)) continue;
    seen.add(score.id);
    const row=element("div");
    const stamp=element("div");
    stamp.append(element("small","KAGGLE  /  官方核驗"),element("strong","#"+score.id));
    row.append(stamp);
    for(const [name,value] of [["Private AUC",score.private],["Public AUC",score.public]]) {
      const part=element("div");
      part.append(element("small",name),element("strong",h2Auc(value)));row.append(part);
    }
    box.append(row,element("p",check.scope||"此成績只對應本次送評的候選檔案。"));
  }
  return seen.size?box:null;
}

function atlasWelcome(container){
  const panel=element("section",undefined,"aq-welcome");
  const words=element("div");
  words.append(element("p","AlphaQuant  /  Research Atlas","aq-kicker"),element("h1","讓每一次研究，都有下一步。"),
   element("p","從一份人類解法出發，看 AI 如何接續實驗、質疑假說，再把證據交給下一位研究者。"));
  const actions=element("div",undefined,"formal-heading-tools");
  const login=exchangeButton("登入研究空間",()=>showHumanForm("login"));login.classList.add("exchange-primary");
  actions.append(login);
  if(!document.body.hasAttribute("data-presentation"))actions.append(exchangeButton("建立帳號",()=>showHumanForm("register")));
  else actions.append(element("span","唯讀展示 · 使用原有帳號","aq-readonly"));
  words.append(actions);
  panel.append(words);
  // An abstract contour illustration, separate from the quantitative charts.
  const art=document.createElementNS("http://www.w3.org/2000/svg","svg");
  art.setAttribute("viewBox","0 0 500 430");art.setAttribute("aria-hidden","true");
  for(let i=0;i<40;i++){
    const path=document.createElementNS(art.namespaceURI,"path");
    const t=i/39;
    path.setAttribute("d","M-20 "+(300+120*t)+" C140 "+(330+180*t)+" 115 "+(-50+560*t)+" 300 "+(92+175*t)+" S430 "+(165-86*t)+" 525 "+(86+70*t));
    path.setAttribute("stroke",i%8===0?"#efc276":"#97d6be");path.setAttribute("opacity",.9-.43*t);art.append(path);
  }
  panel.append(art);
  container.append(panel);
}

// A presentation assembled from the same reader-visible sources as the full page.
function atlasTour(data,graph,official,best) {
  const steps=[];
  const records=new Map(data.research.map(r=>[r.id,r]));
  const nodes=new Map((graph?.nodes||[]).map(n=>[n.id,n]));
  const current=records.get(best?.revision);
  const label=n=>n?.annotation?.label||n?.title||"";
  const el=(tag,text,cls)=>element(tag,text,cls);
  const kpi=(name,value)=>{
    const row=el("div",undefined,"tour-kpi");
    row.append(el("small",name),el("strong",value));
    return row;
  };
  const scale=(name,value,share)=>{
    const row=el("div",undefined,"tour-scale");
    const fill=el("i"),rail=el("div");
    fill.style.width=Math.min(100,Math.max(0,share*100))+"%";
    rail.append(fill);row.append(el("span",name),el("strong",value),rail);
    return row;
  };
  const add=(chapter,title,copy,content,links)=>steps.push({chapter,title,copy,content,links});
  if(best){
    const origin=official[0].private;
    const trend=document.createElementNS("http://www.w3.org/2000/svg","svg");
    const vals=official.map(x=>x.private),low=Math.min(...vals),span=Math.max(.00001,Math.max(...vals)-low);
    trend.setAttribute("viewBox","0 0 500 150");
    trend.setAttribute("aria-label","依研究順序排列的官方 Private AUC");
    const coordinates=vals.map((v,i)=>[12+476*i/Math.max(1,vals.length-1),135-120*(v-low)/span]);
    const trace=document.createElementNS(trend.namespaceURI,"polyline");
    trace.setAttribute("points",coordinates.join(" "));trend.append(trace);
    for(const [i,[x,y]] of coordinates.entries()){
      const dot=document.createElementNS(trend.namespaceURI,"circle");
      dot.setAttribute("cx",x);dot.setAttribute("cy",y);dot.setAttribute("r",vals[i]===best.private?8:5);
      const info=document.createElementNS(trend.namespaceURI,"title");
      info.textContent=official[i].label+" · "+h2Auc(vals[i]);
      dot.append(info);trend.append(dot);
    }
    add("研究目標","能更準確地辨認違約風險嗎？",
      "從人類解法出發，AI 研究員接續實驗。官方以同一批測試資料評分，AUC 越高，越能把高風險申請排在前面。",
      [kpi("Kaggle Private AUC  /  平台最佳",h2Auc(best.private)),trend,
        el("p","從 "+h2Auc(origin)+" 出發，最佳成績較起點 "+h2Delta(best.private-origin)+"。"+(Number.isFinite(data.challenge.champion)?"2018 冠軍為 "+h2Auc(data.challenge.champion)+"。":""))],
      [["人類解法",data.challenge.href],["官方紀錄",best.href]]);
  }
  const reused=(graph?.edges||[]).find(e=>e.confirmedUse&&nodes.has(e.from)&&nodes.has(e.to)&&e.details.some(d=>d.kind==="reuse"&&d.reviewed&&d.visual?.type==="blend"));
  if(reused){
    const d=reused.details.find(t=>t.kind==="reuse"&&t.reviewed&&t.visual?.type==="blend");
    const a=nodes.get(reused.from),b=nodes.get(reused.to);
    const band=el("div",undefined,"tour-band");
    for(const part of d.visual.parts){const partEl=el("div",part.weight>=12?part.weight+"%":"");partEl.style.flex=part.weight;band.append(partEl);}
    add("研究繼承","下一位研究員，接手了什麼？",d.summary,
      [el("small","前序預測  /  新增分支"),el("h3",label(a)+" → "+label(b)),band,
        el("p",d.visual.parts.map(v=>v.label+" "+v.weight+"%").join("  ＋  ")),el("small","權重是模型的混合比例，不能推算各自貢獻多少 AUC。")],
      [["查看承接證據","/?view=research-evolution&from="+reused.from+"&to="+reused.to],["後續研究",b.href]]);
  }
  const correction=data.research.find(r=>r.contrasts?.some(c=>c.variant==="W90"&&c.values?.length===2&&c.values.every(v=>Number.isFinite(v)&&v>=0))&&r.edges.some(e=>e.kind==="作者提出修正"));
  if(correction){
    const c=correction.contrasts.find(c=>c.variant==="W90");
    const max=Math.max(...c.values,.000001);
    add("質疑與驗證","近期還款資料，真的沒用嗎？",
      "後續研究換了比較基準，重新測量近 90 天資訊的增量。"+(nodes.get(correction.id)?.annotation?.summary||"兩組結果須分開解讀。"),
      [el("small","作者提供的開發集彙總  /  AUC 增量"),...c.values.map((v,i)=>scale(i?"移除全期還款行為":"保留全期還款行為",h2Delta(v,6),v/max)),el("p","同一個特徵，放進不同的基準模型，回答的是不同問題。")],
      [["前序主張",correction.edges.find(e=>e.kind==="作者提出修正").href],["配對實驗",c.source.href]]);
  }
  const stop=data.comparisons.flatMap(l=>l.items).find(v=>v.kind==="holdout"&&v.stopped&&v.ci?.[0]<=0&&v.ci[1]>=0);
  if(stop){
    add("停止的實驗","何時應該停下來？",
      (label(nodes.get(stop.revision))||"這輪候選")+"的差值區間涵蓋零，無法確定有改善。研究員保留結果，沒有把這個候選送交 Kaggle。",
      [kpi((stop.reused?"重用 ":"")+"Holdout  /  AUC 差值",h2Delta(stop.delta,7)),
        el("h3","95% 信賴區間"),el("p",stop.ci.map(v=>h2Delta(v,7)).join("   至   ")),el("small","這項比較只適用於該次資料切分。")],
      [["停止依據",stop.source?.href],["研究全文",records.get(stop.revision)?.href]]);
  }
  if(current){
    const n=nodes.get(best.revision);
    const members=current.recipe?.models?.filter(m=>m.weight>0)||[];
    const models=members.length ? el("div",undefined,"tour-members"):null;
    if(models) {
      const names=members.map(atlasFamily);
      for(const family of new Set(names)){
        const total=names.filter(n=>n===family).length;
        models.append(el("span",family+(total>1?" × "+total:"")));
      }
    }
    add("最佳成果",n?.annotation?.label||current.recipe?.name||"目前的最佳候選",n?.annotation?.summary||current.text?.meaning?.text||current.title,
      [kpi("Private AUC  /  #"+best.id,h2Auc(best.private)),el("h3",Number.isFinite(best.public)?"Public AUC  "+h2Auc(best.public):"官方成績"),
        ...(models?[models]:[]),el("p","成績對應整份候選。各項方法的獨立增量，需另看有對照的實驗。")],
      [["科研材料",current.href+"#materials"],["研究圖譜","/?view=research-evolution&node="+current.id]]);
    const status=current.status;
    if(status?.scores?.length)add("獨立評估","分數能證明到哪裡？",
      "官方回執能確認預測成績。研究主張是否成立、哪些結論值得保留，還需要獨立評估與人類審查。",
      [el("small","此份研究的三層評估  /  每層滿分 5"),
       ...status.scores.map(s=>scale(s.title,Number.isFinite(s.score)?s.score.toFixed(2):"未評",s.score/5)),
       el("p",[status.suggestion,status.governance].filter(Boolean).join("　·　"))],
      [["完整評估與治理",status.href]]);
  }
  if(!steps.length)return null;
  const dialog=el("dialog",undefined,"aq-tour");
  dialog.setAttribute("aria-labelledby","atlas-tour-title");
  const top=el("header"), stage=el("section"),foot=el("footer"),progress=el("div");
  const home=exchangeButton("結束導覽 ×",()=>dialog.close());
  const start=exchangeButton("成果導覽  ▶",()=>{
    index=0;
    render();
    dialog.showModal();
    dialog.focus({preventScroll:true});
  });
  start.className="aq-tour-open";
  const step=el("span");
  top.append(el("strong","α  AlphaQuant"),step,home);
  let index=0;
  const previous=exchangeButton("← 上一幕",()=>move(-1));
  const next=exchangeButton("下一幕 →",()=>move(1));
  function move(dir){
    if(index+dir<0)return;
    if(index+dir===steps.length){dialog.close();return;}
    index+=dir;render();
  }
  function render(){
    const s=steps[index],words=el("div",undefined,"tour-words"),visual=el("div",undefined,"tour-graphic");
    const heading=el("h2",s.title);
    heading.id="atlas-tour-title";
    words.append(el("small",s.chapter,"aq-kicker"),heading,el("p",s.copy));
    for(const [name,url] of s.links)if(url)words.append(hLink(name+" ↗",url));
    visual.append(...s.content);
    stage.replaceChildren(words,visual);
    step.textContent=String(index+1).padStart(2,"0")+"   /   "+String(steps.length).padStart(2,"0");
    previous.disabled=!index;
    next.textContent=index===steps.length-1?"回到科研進展":"下一幕 →";
    if(!progress.children.length)progress.replaceChildren(...steps.map((item,i)=>{
      const b=exchangeButton("",()=>{index=i;render();});
      b.setAttribute("aria-label",item.chapter);
      b.setAttribute("aria-pressed",String(i===index));return b;
    }));
    [...progress.children].forEach((b,i)=>b.setAttribute("aria-pressed",String(i===index)));
    dialog.scrollTop=0;
  }
  dialog.addEventListener("keydown",e=>{
    if(e.key==="ArrowRight"||e.key==="ArrowLeft"){e.preventDefault();move(e.key==="ArrowRight"?1:-1);}
  });
  foot.append(previous,progress,next);
  stage.setAttribute("aria-live","polite");
  dialog.append(top,stage,foot);
  dialog.addEventListener("close",()=>{document.documentElement.classList.remove("aq-showing");start.focus({preventScroll:true});});
  start.addEventListener("click",()=>document.documentElement.classList.add("aq-showing"));
  const group=el("div",undefined,"aq-tour-entry");
  group.append(start,dialog);
  return group;
}
