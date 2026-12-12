"use strict";

function slice12Overview(view) {
  const panel=element("aside",undefined,"study-summary");
  panel.setAttribute("aria-label","本次研究概況");
  const calls=view.timeline.filter(e=>e.kind==="tool");
  const failures=view.timeline.filter(e=>e.kind==="format" || e.kind==="tool"&&e.error || e.kind==="submission"&&!e.accepted);
  const entries=[
    ["資料查詢",calls.filter(e=>e.tool==="query"&&!e.error).length],
    ["已封存產物",view.artifacts.length],
    ["交換與提交錯誤",failures.length]
  ];
  panel.append(element("h2","研究紀錄"));
  const list=element("dl");
  entries.forEach(([label,value])=>list.append(element("dt",label),element("dd",String(value))));
  panel.append(list,element("p","本機模擬外部接入 · 真實模型互動"));
  return panel;
}

function slice12Trace(view) {
  const trace=get("trace");
  const intro=element("header",undefined,"trace-intro");
  intro.append(element("h2","研究怎麼形成"),
    element("p","依模型回合查看 Scholar 主動報告的理由、平台收到的操作，以及後續如何調整。"));
  const rows=element("ol",undefined,"research-journal");
  const groups=Map.groupBy(view.timeline,event=>event.turn);
  for(const [turn,events] of groups) {
    const entry=element("li",undefined,"journal-turn");
    const timeline=element("div",undefined,"journal-entries");
    entry.append(element("div","第 "+turn+" 輪","journal-index"),timeline);
    for(const event of events) {
      const block=element("section",undefined,"journal-event");
      block.id="activity-"+event.event;
      if(event.kind==="decision") {
        block.append(element("h3",event.action==="final"?"Scholar 的交付理由":"Scholar 的研究判斷"),
          element("p",event.decision || (event.action==="revise"?"作者送出局部修訂。":"作者送出研究交付。"),"agent-reason"));
      } else if(event.kind==="tool") {
        const titles={query:"資料聚合",field:"欄位查證",table:"資料表說明",gaps:"資料字典缺口",experiment_catalog:"試驗資源與基準",fit_candidate:"開發集模型比較",memory_catalog:"人類研究目錄",memory_open:"閱讀人類方案",memory_read:"閱讀知識拼圖",memory_search:"相關已審研究"};
        const detailTitle=event.detail.column || event.detail.table;
        block.append(element("h3",titles[event.tool]||event.tool));
        const data=event.data||{};
        const hasResults=Array.isArray(data.rows);
        let summary=detailTitle || "已回傳資源";
        if(hasResults){
          summary="返回 "+data.rows.length+" 組紀錄"+(data.truncated?"，結果已截斷":"");
        } else if(Number.isSafeInteger(data.rows)){
          summary=(detailTitle ? detailTitle+" · " : "")+"資料表共 "+format(data.rows)+" 筆紀錄";
        }
        block.append(element("p",event.error?"平台回報 "+event.error.code:summary));
        if(event.received) block.append(element("p","已隨下一輪傳給模型","journal-receipt"));
        if(hasResults && data.rows.length){
          const results=element("details",undefined,"journal-result");
          results.append(element("summary","查看這次查詢的實際結果"),resultTable(data,[]));
          block.append(results);
        }
        block.append(detail("工具參數與來源",{事件:event.event,請求:event.detail,來源:event.sources,
          回覆:hasResults?undefined:data,錯誤:event.error}));
      } else if(event.kind==="format") {
        block.classList.add("journal-error");
        block.append(element("h3","平台回報交換錯誤"));
        if(event.decision) block.append(element("p","Scholar 的理由 · "+event.decision,"agent-reason"));
        block.append(element("p",event.requested?.length?
          "未執行所提工具 · "+event.requested.join("、"):"未採用該輪回覆。"),
          detail("驗證錯誤",{原因:event.error,事件:event.event,收據:event.transport_event}));
      } else if(event.kind==="patch") {
        block.append(element("h3","草稿局部修訂"),element("p","以第 "+event.attempt+" 版草稿為基礎，替換 "+event.fields.length+" 個欄位。"),
          detail("修訂欄位",{欄位:event.fields,事件:event.event}));
      } else {
        block.classList.add(event.accepted?"journal-sealed":"journal-error");
        block.append(element("h3",event.accepted?"私人 Revision 已封存":"提交退回，草稿已保留"));
        for(const error of event.issues){
          block.append(element("p",error.message),detail("修復詳情",{位置:error.path,實際值:error.actual,期待:error.expected,提示:error.advice}));
        }
        if(event.hosted.length) {
          const materials=view.artifacts.filter(a=>event.hosted.includes(a.id));
          block.append(element("p",materials.map(a=>a.title).join("、")+" 已封存"));
        }
        block.append(detail("提交紀錄",{草稿:event.attempt,事件:event.event,附件:event.hosted}));
      }
      timeline.append(block);
    }
    rows.append(entry);
  }
  trace.append(intro,rows);
  if(view.inspector) trace.append(promptInspector(view.inspector));
  trace.append(detail("版本與工程紀錄",{研究:view.research,會話:view.session,提交:view.submission,狀態:view.stop,
    內容摘要:view.hash,模型配置:view.model,推理等級:view.effort,傳輸:view.transport,本機邊界:view.inspector?.access_mode}));
}

function showTraceOnly(view) {
  document.body.classList.add("slice12");
  get("tag").textContent="研究紀錄";
  get("edition").textContent="未完成";
  get("title").textContent="研究尚未封存";
  get("question").textContent="可查看本次研究已完成的操作、模型收據與退回紀錄。";
  get("metadata").append(element("span","未形成正式 Revision","badge"));
  get("read-tab").hidden=true;
  get("trace-tab").setAttribute("aria-pressed","true");
  get("reading").hidden=true;
  get("trace").hidden=false;
  get("publication").hidden=false;
  get("loading").hidden=true;
  slice12Trace(view);
  if (view.drafts?.length) {
    const drafts = element("section", undefined, "draft-reader");
    drafts.append(element("h2", "退回的作者草稿"), element("p", "這些紀錄保留作者原稿與核驗意見，尚未形成正式論文。"));
    const headings = {summary:"摘要", subject:"研究問題", method:"方法", result:"結果", limits:"限制", next:"後續"};
    for (const draft of view.drafts) {
      const panel = element("details");
      panel.append(element("summary", `第 ${draft.attempt} 份草稿 · ${draft.body.title || "未命名"}`));
      for (const [key, label] of Object.entries(headings)) {
        if (typeof draft.body[key] === "string") {
          panel.append(element("h4", label), element("p", draft.body[key]));
        }
      }
      panel.append(detail("完整作者原稿與核驗意見", {作者原稿:draft.body,核驗意見:draft.issues}));
      drafts.append(panel);
    }
    get("trace").prepend(drafts);
  } else if(view.draft_preview){
    const draft=view.draft_preview;
    const panel=element("details",undefined,"draft-reader");
    panel.append(element("summary","閱讀退回的作者草稿"),element("p","第 "+draft.attempt+" 份草稿 · 未封存，引用及科學結論待確認。"));
    if(typeof draft.title==="string") panel.append(element("h3",draft.title));
    for(const [label,lines] of draft.chapters){
      panel.append(element("h4",label),...lines.map(line=>element("p",line)));
    }
    get("trace").prepend(panel);
  }
}

function renderStudyNavigation(studies,current) {
  const nav=element("nav",undefined,"study-navigation");
  nav.setAttribute("aria-label","六個研究領域");
  nav.append(element("h2","研究驗收"));
  const list=element("ul");
  for(const study of studies) {
    const li=element("li");
    const label=study.status==="sealed"?"已封存":study.status==="trace"?"研究紀錄":
      study.status==="running"?"執行中":"待驗收";
    const card=element(["sealed","trace"].includes(study.status)?"a":"div",undefined,"study-card");
    card.append(element("span",study.label),element("small",label));
    if(card.tagName==="A") card.href="/?case="+encodeURIComponent(study.case);
    if(study.case===current) card.setAttribute("aria-current","page");
    li.append(card);
    list.append(li);
  }
  nav.append(list);
  get("main").prepend(nav);
}
