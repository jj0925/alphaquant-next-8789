"use strict";

const areaNames = {
  problem_objective:"問題與目標",data_representation:"資料與表徵",methods_modeling:"方法與建模",
  evaluation_validation:"評估與驗證",discovery_interpretation:"發現與解釋",decision_application:"決策與應用"
};
const relationNames={supports:"支持",refutes:"反駁",limits:"限制"};
const artifactNames={dataset:"資料表 · CSV",figure:"統計圖 · SVG",experiment:"實驗紀錄 · JSON",document:"研究文件 · 文字",code:"受控運算程式",model:"文字模型",other:"研究決策清單"};


function renderOverview(content) {
  const contribution=content.contribution;
  const tags=element("div",undefined,"research-chips");
  [contribution.short_label,...contribution.secondary,...contribution.topics]
    .filter(Boolean).forEach(tag=>tags.append(element("span",tag,"soft-chip")));
  if(tags.childElementCount) get("metadata").after(tags);
  const {positioning,content:plan,lifecycle}=content.overview;
  const panel=element("details",undefined,"overview-fold");
  panel.append(element("summary","展開研究定位與方法"));
  const data=element("dl");
  const delivery={preliminary_investigation:"前置調查",research_gap:"研究缺口",proposal:"研究提案"};
  const points=[
    ["研究領域", [areaNames[positioning.primary_area] || "暫未分類",...(positioning.secondary_areas||[]).map(k=>areaNames[k]||k)].join("／")],
    ["交付",delivery[plan.deliverable_type]||plan.deliverable_type],
    ["研究對象",positioning.subject],["研究動機",positioning.motivation],
    ["本輪方法",plan.executed.join("；") || "尚未執行"],["下一步",plan.next_approach || "未提出"],
    ["研究價值",plan.value],["研究關聯",lifecycle.relations.length?"已記錄，詳見原交付":"本輪未建立跨研究關聯"]
  ];
  for(const [label,value] of points) {
    data.append(element("dt",label),element("dd",value));
  }
  panel.append(data);
  get("metadata").after(panel);
}

function makeVisual(v, evidence, source, openEvidence) {
  const card=element("figure",undefined,"research-visual");
  card.dataset.visual=v.id;
  card.append(element("div","結果比較","eyebrow"),element("h3",v.title));
  const viewport=element("div",undefined,"grid-wrap");
  const table=element("table");
  const head=table.createTHead().insertRow();
  const countIndex=v.metric==="count" ? -1 : source.columns.indexOf("count");
  const headings=[v.category_label,v.metric_label+(v.unit?("（"+v.unit+"）"):"")];
  if(countIndex>=0) headings.push("組內紀錄數");
  for(const label of headings) {
    const th=element("th",label); th.scope="col"; head.append(th);
  }
  const body=table.createTBody();
  for(const row of v.rows) {
    const tr=body.insertRow();
    tr.append(element("td",row.category),element("td",row.display,"number"));
    if(countIndex>=0) tr.append(element("td",format(source.rows[row.source_row][countIndex]),"number"));
  }
  viewport.append(table); card.append(viewport);
  if(v.chart) {
    const chart=element("div",undefined,"bar-chart");
    chart.setAttribute("role","group"); chart.setAttribute("aria-label",v.title+"，從零起算的長條圖");
    const max = v.scale==="percent" ? 100 : (Math.max(...v.rows.map(row=>Number(row.value))) || 1);
    for(const row of v.rows) {
      const lane=element("div",undefined,"bar-lane");
      const meter=element("meter");
      meter.min=0; meter.max=max; meter.value=Number(row.value);
      meter.setAttribute("aria-label",row.category+" "+row.display+" "+v.unit);
      lane.append(element("span",row.category,"bar-label"),meter,element("span",row.display,"number"));
      chart.append(lane);
    }
    card.append(chart,element("p",v.scale==="percent"?"刻度 0～100%":"以 0 為起點 · 單位："+v.unit,"chart-note"));
  }
  const note=element("figcaption",v.caption);
  const jump=element("button","查閱證據","cite");
  jump.type="button"; jump.setAttribute("aria-haspopup","dialog");
  jump.addEventListener("click",()=>openEvidence(evidence.id,jump));
  note.append(jump);
  card.append(note);
  return card;
}

function makeDeepVisual(visual, evidence, openEvidence) {
  const block=element("figure",undefined,"research-visual deep-visual");
  block.dataset.visual=visual.id;
  const names=visual.columns.map(column=>column.replace(/(^|:)[a-z_]\w*\./i,"$1"));
  const captions=names.map(name=>name==="count"?"列數":name.replace(/^distinct:/,"去重 "));
  const columns=visual.columns.map((column,index)=>
    captions.indexOf(captions[index])===captions.lastIndexOf(captions[index]) ? captions[index] : column);
  const table=resultTable({...visual,columns},[]);
  table.querySelectorAll("th").forEach((header,index)=>{
    header.title=visual.columns[index];
    if (/^[A-Z0-9]{1,8}$/.test(columns[index])) header.classList.add("compact-column");
    const parts=columns[index].split(/(?<=[:_])/);
    header.replaceChildren(parts[0]);
    for (const part of parts.slice(1)) header.append(element("wbr"),part);
  });
  block.append(element("h3",visual.title),table);
  if (visual.chart) {
    const metric=visual.columns.indexOf(visual.chart_metric);
    const scores=visual.rows.map(row=>row[metric]).filter(Number.isFinite);
    const min=Math.min(0,...scores), max=Math.max(0,...scores);
    const group=element("div",undefined,"deep-chart");
    group.setAttribute("role","group");
    group.setAttribute("aria-label",visual.chart_metric+"，單位 "+visual.unit);
    group.append(element("p",visual.chart_metric+" · "+visual.unit+" · "+format(min)+" ～ "+format(max)));
    for (const row of visual.rows) {
      const value=row[metric];
      if (!Number.isFinite(value)) continue;
      const label=row.slice(0,visual.dimension_count).map(x=>x??"缺值").join(" / ");
      const line=element("div",undefined,"bar-lane");
      const meter=element("meter");
      meter.min=min; meter.max=max===min?min+1:max; meter.value=value;
      meter.setAttribute("aria-label",label+" "+visual.chart_metric);
      line.append(element("span",label,"bar-label"),meter,element("span",format(value),"number"));
      group.append(line);
    }
    block.append(group);
  }
  if (visual.formula) block.append(element("pre",visual.formula,"research-formula"));
  const details=element("figcaption",visual.caption);
  const cite=element("button","查閱表圖依據","cite");
  cite.type="button";
  cite.setAttribute("aria-haspopup","dialog");
  cite.addEventListener("click",()=>openEvidence(evidence.id,cite));
  details.append(" ",cite);
  block.append(details);
  return block;
}

function inlineDeepArtifact(item) {
  const content=element("figure",undefined,"research-visual");
  content.append(element("h3",item.title),element("p",item.purpose));
  const link=element("a","開啟封存產物");
  link.href="#artifact-"+item.id;
  if (item.mime==="image/svg+xml") {
    const button=element("button","在正文預覽","action-control");
    button.type="button";
    button.addEventListener("click",async()=>{
      button.disabled=true;
      try {
        const r=await reviewFetch("/api/artifact/"+encodeURIComponent(item.id));
        if (!r.ok) throw Error("無法讀取私有圖檔。");
        const img=element("img");
        img.src=URL.createObjectURL(await r.blob()); img.alt=item.title;
        img.addEventListener("load",()=>URL.revokeObjectURL(img.src),{once:true});
        button.replaceWith(img);
      } catch (err) {
        button.textContent=err.message;
        button.disabled=false;
      }
    });
    content.append(button," ");
  }
  content.append(link);
  return content;
}

function artifactsPanel(items,view,openEvidence) {
  const section=element("section",undefined,"artifact-shelf");
  section.setAttribute("aria-label","實際科研產物");
  section.id="study-artifacts";
  section.append(element("p","可閱讀的研究材料","eyebrow"),element("h2","科研產物"));
  for(const item of items) {
    const card=element("div",undefined,"artifact-item");
    card.id="artifact-"+item.id;
    card.append(element("div",artifactNames[item.kind]||item.kind,"eyebrow"),element("h3",item.title),
                element("p",item.purpose),element("p","私人 Revision 已接收 · "+new Intl.NumberFormat("zh-TW").format(item.size)+" bytes","note"));
    if(item.content_type==="query_result_projection"){
      const facts=element("ul",undefined,"artifact-facts");
      facts.append(element("li",item.row_count+" 列 · "+item.fields.length+" 個欄位"),
                   element("li","資料來自已送達的探索查詢"),element("li","科學有效性待審查"));
      card.append(facts);
      const evidence=Object.values(view.evidence.evidence).find(e=>e.source.response_event===item.provenance.response_event);
      const cited=element("button","查閱產物依據","cite");
      cited.type="button";
      if(evidence){
        cited.setAttribute("aria-haspopup","dialog");
        cited.addEventListener("click",()=>openEvidence(evidence.id,cited));
      } else {
        cited.addEventListener("click",()=>{
          get("trace-tab").click();
          const activity=get("activity-"+item.provenance.response_event);
          if(activity) {
            const result=activity.querySelector(".journal-result");
            if(result) result.open=true;
            activity.tabIndex=-1;
            activity.focus();
            activity.scrollIntoView({block:"center"});
          }
        });
      }
      card.append(cited);
    }
    const block=view.evidence.visuals[item.visual];
    if(block) {
      const evidence=view.evidence.evidence[block.evidence];
      const source=view.evidence.references[evidence.ref].data;
      const relation=element("p",block.title,"note");
      const cite=element("button","查閱產物依據","cite");
      cite.type="button";
      cite.setAttribute("aria-haspopup","dialog");
      cite.addEventListener("click",()=>openEvidence(evidence.id,cite));
      relation.append(cite);
      card.append(relation);
      if(item.kind==="dataset" && source.columns.includes("count") && block.metric!=="count" &&
          !item.fields?.includes("source_count")) {
        card.append(element("p","此版封存 CSV 收錄組別與比率。組內紀錄數可在正文表格與原始查詢結果查看。","artifact-scope"));
      }
    }
    const preview=element("div",undefined,"artifact-preview");
    const button=element("button","預覽實際內容","action-control");
    button.type="button";
    button.addEventListener("click",async()=>{
      button.disabled=true;
      try {
        const response=await reviewFetch("/api/artifact/"+encodeURIComponent(item.id));
        if(!response.ok) throw new Error("目前無法開啟此私人產物。");
        const blob=await response.blob();
        const url=URL.createObjectURL(blob);
        const link=element("a","下載實際檔案");
        link.href=url; link.download=item.filename;
        if(item.mime==="image/svg+xml"){
          const img=element("img");img.src=url;img.alt=item.title;
          preview.replaceChildren(img,link);
        } else if(view.artifact_previews?.[item.id]?.length) {
          const rows=view.artifact_previews[item.id];
          const columns=item.content_type==="query_result_projection"?item.fields:["category","display_value"];
          const labels=item.content_type==="query_result_projection"?
            item.fields.map(col=>col==="count"?"組內紀錄數":col.split(".").pop()):["組別","顯示值"];
          if(!item.content_type && "source_count" in rows[0]) { columns.push("source_count"); labels.push("組內紀錄數"); }
          const formatted=resultTable({columns:labels,rows:rows.map(row=>columns.map(col=>
            col==="display_value" ? row[col]+" "+row.unit : row[col]))},[]);
          const original=element("details");
          original.append(element("summary","查看封存 CSV 原文"),element("pre",await blob.text()));
          preview.replaceChildren(formatted,link,original);
        } else {
          preview.replaceChildren(element("pre",await blob.text()),link);
        }
        button.textContent="已載入封存內容";
      } catch(err) {
        preview.textContent=err.message;button.disabled=false;
      }
    });
    card.append(button,preview,detail("來源與完整性",{Artifact:item.id,Session:item.session_id,
      資料來源:item.provenance,生成:item.generation,位元組:item.size,"SHA-256":item.sha256,提交狀態:item.status,
      實際欄位:item.fields,欄位對照:item.column_mapping,組內紀錄數欄:item.group_count_column,作者指定分母欄:item.denominator_column}));
    section.append(card);
  }
  return section;
}

function promptInspector(info) {
  const panel=element("details",undefined,"inspector");
  panel.append(element("summary","Prompt 與模型配置"));
  panel.append(element("p",info.observability,"description"),
               element("p",info.profile+" · "+info.configuration.model_requested+"／"+info.configuration.effort_requested,"eyebrow"));
  const modules=element("div",undefined,"module-list");
  info.modules.forEach(m=>{
    const block=element("details",undefined,"module");
    block.append(element("summary",m.name+" · "+m.change),element("p",m.purpose),element("p","載入："+m.when,"description"),
                 element("p",m.boundary,"description"),element("p",m.tests,"description"),
                 detail("來源與版本",{來源:m.source,版本:m.version,原檔雜湊:m.sha256,文字雜湊:m.input_sha256}),
                 element("pre",m.text));
    if(m.redactions) block.append(element("p","遮蔽 "+m.redactions+" 段。"));
    modules.append(block);
  });
  panel.append(element("h3","使用的指引"),modules);
  const order=element("ol",undefined,"assembly-order");
  info.order.forEach(s=>order.append(element("li",s.label+" · "+s.bytes+" bytes")));
  panel.append(element("h3","組裝順序與優先級"),element("p",info.precedence),order,element("p",info.dynamic));
  const selector=element("select");
  selector.id="prompt-round";
  const label=element("label","模型回合");
  label.htmlFor=selector.id;
  info.rounds.forEach((r,i)=>{
    const option=element("option","第 "+r.turn+" 輪 · 輸入事件 "+r.event);
    option.value=i;selector.append(option);
  });
  const meta=element("p",undefined,"prompt-summary");
  const raw=element("pre",undefined,"prompt-raw");
  raw.id="prompt-effective";
  const details=element("details",undefined,"effective");
  details.append(element("summary","查看這一輪實際送出的完整輸入"),raw);
  const receipt=element("div");
  const update=()=>{
    const r=info.rounds[Number(selector.value)];
    const prev=info.rounds[Number(selector.value)-1];
    if(!r) {meta.textContent="此 Session 無模型輸入。"; return;}
    const added=r.included.filter(e=>!prev || !prev.included.includes(e));
    meta.textContent=(r.status||"無完成收據")+" · 新增回傳："+(added.join("、")||"無新工具回傳，可能有草稿或修復")+
      " · 輸入 "+(r.usage?.input_tokens??"未知")+" tokens"+(r.redactions?" · 遮蔽 "+r.redactions+" 段":" · 無遮蔽");
    raw.textContent=r.stdin;
    receipt.replaceChildren(detail("該輪收據與原文雜湊",{事件:r.event,收據:r.receipt_event,thread:r.thread,SHA256:r.sha256,usage:r.usage}));
  };
  selector.addEventListener("change",update); update();
  panel.append(element("h3","逐輪實際輸入"),label,selector,meta,details,receipt);
  const diff=element("details",undefined,"prompt-diff");
  const is12=info.profile.startsWith("scholar-slice12");
  diff.append(element("summary",is12?"與 Slice 1.1 指引比較":"與 Slice 1 指引比較"),
    element("p",is12?"Core 沿用。寫作、交付、接入指引各自更新。研究方向由單次 Brief 提供。":
      "核心沿用。寫作、交付與橋接各自管理。"));
  const code=element("pre");
  for(const line of info.diff.split("\n")) {
    code.append(element("span",line+"\n",line.startsWith("+")?"diff-add":line.startsWith("-")?"diff-remove":""));
  }
  diff.append(code);panel.append(diff);
  return panel;
}
