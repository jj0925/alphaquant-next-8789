"use strict";

const exchangeStates = {queued:"等待評估", reviewing:"評估中", interrupted:"評估中斷", needs_material:"等待補件",
  ready:"完成評估，待處置", admitted:"已准入", rejected:"已退回", superseded:"已提交新版"};
const exchangeScores = {supported:"有證據支持", not_assessed:"尚未評估", not_applicable:"不適用",
  insufficient:"證據不足", resource_limited:"受資源限制", confirmed:"核驗一致", inconsistent:"核驗不一致", partial:"部分核驗"};
const exchangeArm = {abstract:"摘要", background:"研究背景", hypothesis_value:"研究問題與價值",
  methods:"研究方法", results:"結果", discussion_limits:"討論與限制", conclusion:"結論", references:"參考資料"};

async function exchangeReply(route, body) {
  const response = await reviewFetch("/api/h/research/" + route, body === undefined ? {} :
    {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  if (!response.ok) {
    const data = response.headers.get("content-type")?.includes("application/json") ? await response.json() : {};
    throw new Error(data.error || "目前無法讀取科研連線或評估紀錄。");
  }
  return response.json();
}

function exchangeButton(title, action) {
  const button = element("button", title, "exchange-button");
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function exchangePanel(title) {
  const box = element("section", undefined, "exchange-panel");
  box.append(element("h2", title));
  return box;
}

function renderConnections(catalog, rows) {
  const details = element("details", undefined, "exchange-panel");
  details.append(element("summary", "Agent 科研連線"));
  const form = element("form", undefined, "exchange-form");
  const name = element("input");
  name.required = true;
  name.maxLength = 120;
  name.placeholder = "例如  還款行為重現";
  const label = element("label", "科研任務");
  label.append(name);
  const expiry = element("select");
  for (const [value, text] of [[1,"1 小時"],[24,"24 小時"],[168,"7 天"]]) {
    const option = element("option", text);
    option.value = value;
    expiry.append(option);
  }
  expiry.value = "24";
  const expires = element("label", "連線效期");
  expires.append(expiry);
  const selected = element("fieldset");
  selected.append(element("legend", "授權人類方案"));
  const solutionInputs = catalog.solutions.map(solution => {
    const item = element("label", undefined, "exchange-check");
    const check = element("input");
    check.type = "checkbox";
    check.checked = catalog.solutions.length === 1;
    item.append(check, element("span", solution.title + " · v" + solution.ref.revision));
    selected.append(item);
    return [{solution_id:solution.ref.solution_id, solution_revision:solution.ref.revision}, check];
  });
  const local = element("input");
  local.type = "checkbox";
  const scope = element("label", undefined, "exchange-check");
  scope.append(local, element("span", "另外允許取得本機示範程式及引導"));
  const submit = element("button", "產生連線", "exchange-button exchange-primary");
  const notice = element("p", undefined, "exchange-notice");
  notice.setAttribute("role", "status");
  const links = element("div", undefined, "exchange-links");
  form.append(label, expires, selected);
  if (hasHumanAdmin()) form.append(scope);
  form.append(submit, notice, links);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    notice.textContent = "";
    links.replaceChildren();
    try {
      const data = await exchangeReply("connections", {title:name.value, hours:Number(expiry.value),
        solutions:solutionInputs.filter(([,check]) => check.checked).map(([ref]) => ref), local_resources:local.checked});
      const invite = location.origin + "/api/s/connect#" + data.token;
      const output = element("input");
      output.setAttribute("aria-label", "Agent 邀請連結");
      output.readOnly = true;
      output.value = invite;
      const copy = exchangeButton("複製連線", async () => {
        try {
          await navigator.clipboard.writeText(invite);
          notice.textContent = "已複製。";
        } catch {
          output.select();
          notice.textContent = "已選取連結，可以手動複製。";
        }
      });
      links.append(output, copy);
      notice.textContent = "將這串連線交給 Agent。請勿公開轉貼。";
      const list = await exchangeReply("records");
      updateConnections(list.connections);
    } catch (error) {
      notice.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  const history = element("div", undefined, "exchange-rows");
  const updateConnections = entries => {
    history.replaceChildren();
    for (const task of entries) {
      const line = element("div", undefined, "exchange-row");
      const active = !task.revoked && task.expires > Date.now() / 1000;
      line.append(element("strong", task.title),
                  element("small", active ? "期限 " + new Date(task.expires * 1000).toLocaleString("zh-TW") : "已失效"));
      if (active) line.append(exchangeButton("撤銷", async () => {
        if (!confirm("撤銷後，這串連線將無法繼續讀取或提交。")) return;
        try {
          await exchangeReply("revoke", {id:task.id});
          updateConnections((await exchangeReply("records")).connections);
          notice.textContent = "已撤銷連線。";
        } catch (error) {
          notice.textContent = error.message;
        }
      }));
      history.append(line);
    }
  };
  updateConnections(rows);
  details.append(form, history);
  return details;
}

function renderRubric(rubric) {
  const contents = element("div", undefined, "exchange-rules");
  contents.append(element("p", rubric.version + " · " + rubric.aggregation, "m-meta"));
  for (const layer of rubric.layers) {
    const section = element("section");
    section.append(element("h3", layer.title));
    for (const dim of layer.dimensions) {
      const list = element("ol");
      list.append(...dim.criteria.map(detail => element("li", detail)));
      section.append(demoDisclosure(dim.title, list));
    }
    contents.append(section);
  }
  return demoDisclosure("閱讀評分規則", contents);
}

function researchCheckSummary(check) {
  if (check.id.startsWith("content:")) return check.status === "confirmed" ? "附件完整" : "附件異常";
  if ((check.kind === "author_auc" || check.scope === "submitted label/score values only") &&
      check.status === "confirmed") return "作者資料重算一致";
  if (check.kind === "aggregate" && check.status === "partial") return "附件彙總已核對";
  if (check.status === "confirmed") {
    const category = {auc:"可信逐筆 AUC 已重算", paired_auc:"可信逐筆 AUC 已重算",
      kaggle:"新 Kaggle 官方評分", kaggle_history:"既有 Kaggle 官方成績已核驗"}[check.kind];
    if (category) return category;
  }
  if (check.status === "not_assessed") return "尚未核驗";
  return exchangeScores[check.status] || check.status;
}

function researchCheckDetails(check) {
  const details = element("div", undefined, "research-check-details");
  if (Number.isFinite(check.actual)) details.append(element("p", "重算 " + check.actual.toFixed(8)));
  if (Number.isFinite(check.claimed)) details.append(element("p", "所報數值 " + check.claimed.toFixed(8)));
  if (Number.isFinite(check.baseline) && Number.isFinite(check.candidate)) {
    details.append(element("p", "基線 " + check.baseline.toFixed(8) + " → 候選 " + check.candidate.toFixed(8)));
  }
  if (check.actual && typeof check.actual === "object") for (const [key,value] of Object.entries(check.actual)) {
    details.append(element("p", key + "  " + (Number.isFinite(value) ? value.toFixed(8) : String(value))));
  }
  if (check.official) {
    const row = check.official;
    details.append(element("p", [row.id && "#" + row.id, row.submitted, row.state].filter(Boolean).join(" · ")),
                   element("p", "Public " + (row.public ?? "未取得") + " · Private " + (row.private ?? "未取得")));
  }
  const aggregation = {pooled_oof:"合併 OOF",mean_fold:"逐折平均",holdout:"Holdout"}[check.aggregation];
  if (aggregation) details.append(element("p", aggregation + (check.rows ? " · " + check.rows.toLocaleString() + " 筆" : "")));
  if (check.interval?.lower != null) details.append(element("p", "配對 95% CI [" + check.interval.lower.toFixed(8) +
       ", " + check.interval.upper.toFixed(8) + "]" + (check.interval.p_value == null ? "" : " · p " + check.interval.p_value.toPrecision(3))));
  for (const value of [check.scope, check.reason, check.limitations, check.interval?.scope, check.interval?.reason])
    if (value) details.append(element("p", value, "m-meta"));
  const provenance = element("div", undefined, "research-trace");
  if (check.protocol) for (const [name, key] of [["資料版本","dataset"],["切分","split"],["切分 Seed","seed"]])
    provenance.append(element("p", name + " · " + check.protocol[key]));
  if (check.prediction_seed != null) provenance.append(element("p", "預測 Seed · " + check.prediction_seed));
  if (check.supplemental_at) provenance.append(element("p", "補核驗時間 · " + new Date(check.supplemental_at).toLocaleString("zh-TW")));
  if (check.rows) provenance.append(element("p", "樣本 " + check.rows.toLocaleString() + " 筆"));
  for (const [name, value] of [["附件 SHA-256",check.sha256],["候選 SHA-256",check.candidate_sha256],["平台對照 SHA-256",check.trusted_sha256],
                               ["局部輸入 SHA-256",check.input_sha256],["附件欄位",check.pointer]]) {
    if (value) provenance.append(element("p", name + " · " + value));
  }
  if (check.program) provenance.append(element("pre", JSON.stringify(check.program, null, 2)));
  if (check.limits) provenance.append(element("p", "輸入最多 64 KiB、512 列。程式沒有檔案或網路能力。"));
  if (check.operations != null) provenance.append(element("p", check.operations + " 次運算 · CPU " +
    check.runtime_cpu_seconds + " 秒 · 含規劃 " + check.wall_seconds + " 秒"));
  if (provenance.childNodes.length) details.append(demoDisclosure("版本、條件與運算紀錄", provenance));
  return details;
}


const kaggleOutcomes = {
  scored:"評分完成", waiting_for_score:"等待評分", submission_failed:"提交或評分失敗",
  submission_unconfirmed:"送達狀態待確認", platform_quota_exhausted:"平台額度不足",
  kaggle_quota_exhausted:"Kaggle 額度不足", api_rate_limited:"Kaggle API 限流",
  submission_disabled:"提交未開放", lookup_failed:"查詢失敗", busy:"官方評分繁忙", invalid_candidate:"候選檢查失敗"
};

function officialRetry(record, check) {
  const latest = record.kaggle_updates?.[check.id];
  const events = (record.kaggle_actions || []).filter(item => item.check === check.id);
  const name = check.artifact ? record.srp.artifacts.find(item => item.id === check.artifact)?.name : "";
  const state = latest?.outcome === "scored" ? "scored" : events[0]?.outcome || latest?.outcome || check.outcome ||
    (check.official?.private != null ? "scored" : check.reason?.includes("本次官方提交額度") ? "platform_quota_exhausted" : "");
  const row = element("section", undefined, "e-repair-card");
  const feedback = element("p", events[0]?.reason || check.reason, "m-meta");
  feedback.setAttribute("role","status");
  row.append(element("h4", name || "Kaggle 官方候選"),
    element("strong", kaggleOutcomes[state] || "尚未取得官方評分", "exchange-state"), feedback);
  if (latest?.id || check.official?.id) {
    const official = latest || check.official;
    row.append(researchCheckDetails({official, scope:"同一封存候選的官方回執"}));
  }
  if (hasHumanAdmin() && ["ready","needs_material","admitted"].includes(record.state) && state !== "scored") {
    const actions = element("div", undefined, "e-repair-actions");
    const query = new URLSearchParams({id:record.id,check:check.id});
    for (const [route, label] of [["kaggle-retry","重新提交官方評分"],["kaggle-refresh","查詢既有成績"]]) {
      const button = exchangeButton(label, async () => {
        if (route === "kaggle-retry" && !confirm("使用原封存候選？若官方查無同一候選且額度足夠，可能消耗一次提交。")) return;
        const buttons = [...actions.querySelectorAll("button")];
        buttons.forEach(item => item.disabled = true);
        feedback.textContent = "正在核對封存檔案及官方紀錄…";
        try {
          const result = await exchangeReply(route + "?" + query, {});
          row.querySelector("strong").textContent = kaggleOutcomes[result.outcome] || result.outcome;
          feedback.replaceChildren(document.createTextNode(result.reason + " "),
            exchangeButton("讀取最新回執", () => location.reload()));
          if (result.outcome === "scored") {
            location.reload();
            return;
          }
        } catch (error) {
          feedback.textContent = error.message;
        }
        buttons.forEach(item => item.disabled = false);
      });
      actions.append(button);
    }
    row.append(actions);
  }
  if (events.length) {
    const list = element("ul");
    for (const item of events) list.append(element("li", new Date(item.at).toLocaleString("zh-TW") + " · " +
      (item.operation === "retry" ? "重試" : "查詢") + " · " + (kaggleOutcomes[item.outcome] || item.outcome)));
    row.append(demoDisclosure("查詢與重試紀錄", list));
  }
  return row;
}

function reviewLifecycle(record, evidenceLink) {
  const wrap = element("section", undefined, "e-repair-card");
  const history = record.review_history || [];
  const active = history.some(item => item.state === "running");
  const eligible = ["ready","needs_material","admitted","rejected"].includes(record.state) && record.evaluation?.layers;
  if (!hasHumanAdmin() || (!eligible && !history.length)) return wrap;
  wrap.append(element("h3","重新審查"));
  const toolbar = element("div", undefined, "e-repair-actions");
  if (active) {
    toolbar.append(element("span","重審進行中，仍顯示上一份正式評估。","m-meta"),
      exchangeButton("更新重審狀態", () => location.reload()));
  } else if (eligible) {
    const open = exchangeButton("重新審查", () => openReconsideration(record, open));
    open.setAttribute("aria-haspopup","dialog");
    toolbar.append(open);
  }
  wrap.append(toolbar);
  const claims = new Map(record.srp.claims.map(item => [item.id, item.statement]));
  const findings = (review, item) => {
    const before = review.previous;
    const change = element("div", undefined, "exchange-rows");
    change.append(element("p", review.request.reason),
      element("small", "啟動 " + new Date(review.request.at).toLocaleString("zh-TW") +
        (review.finished ? " · 結束 " + new Date(review.finished).toLocaleString("zh-TW") : ""), "m-meta"));
    if (review.request.guidance) change.append(element("p", "查核指引 · " + review.request.guidance));
    if (review.request.targets.length) change.append(element("p", review.request.targets.map(id =>
      claims.get(id) || before.checks?.find(check => check.id === id)?.title || id).join("；"), "m-meta"));
    if (review.state === "failed") change.append(element("p", item.summary, "exchange-notice"));
    if (review.state === "completed") {
      const format = score => score == null ? "—" : score + "／5";
      const priorDims = new Map(before.layers.flatMap(layer => layer.dimensions.map(dim => [dim.id,dim])));
      const criteria = new Map((item.rubric?.layers || []).flatMap(layer => layer.dimensions.map(dim => [dim.id,dim.title || dim.id])));
      change.append(element("p", "本次判讀 · " + item.summary));
      for (const layer of item.layers) {
        const old = before.layers.find(other => other.id === layer.id);
        change.append(element("p", layer.title + "　" + format(old?.score) + " → " + format(layer.score)));
        for (const dim of layer.dimensions) {
          const prior = priorDims.get(dim.id);
          if (prior && (dim.score !== prior.score || dim.status !== prior.status || dim.reason !== prior.reason || dim.limitation !== prior.limitation)) {
            const body = element("div");
            body.append(element("p","前次 · " + format(prior.score) + " · " + prior.reason),
              element("p","本次 · " + format(dim.score) + " · " + dim.reason),
              element("p","限制 · " + dim.limitation, "m-meta"));
            if (evidenceLink && review.id === record.evaluation?.reconsideration?.id)
              for (const id of dim.evidence) body.append(evidenceLink(id));
            change.append(demoDisclosure(criteria.get(dim.id) || dim.id, body));
          }
        }
      }
      const allChecks = result => [...(result.checks || []), ...(result.supplemental_checks || [])];
      const previousChecks = new Map(allChecks(before).map(check => [check.id, JSON.stringify(check)]));
      const receipts = allChecks(item).filter(check => previousChecks.get(check.id) !== JSON.stringify(check));
      for (const check of receipts) change.append(demoDisclosure("核驗更新 · " + (check.title || check.scope), researchCheckDetails(check)));
      if (!receipts.length) change.append(element("small", "未出現變更的程式核驗收據。", "m-meta"));
      const additions = item.knowledge.filter(id => !before.knowledge.includes(id));
      const removals = before.knowledge.filter(id => !item.knowledge.includes(id));
      for (const [label, ids] of [["新增建議",additions],["移除建議",removals]]) {
        if (ids.length) change.append(element("p", label + " · " + ids.map(id => claims.get(id) || id).join("；")));
      }
    }
    change.append(demoDisclosure("讀取前次評估與核驗", renderExternalEvaluation(before)));
    if (review.state === "completed")
      change.append(demoDisclosure("讀取此次完整評估", renderExternalEvaluation(item, review.id === record.evaluation?.reconsideration?.id ? evidenceLink : undefined)));
    return change;
  };
  if (history.length) {
    const records = element("div", undefined, "exchange-rows");
    for (const review of history) {
      const at = new Date(review.request.at).toLocaleString("zh-TW");
      const scope = review.request.scope === "targeted" ? "局部重審" : "完整重審";
      records.append(demoDisclosure(at + " · " + scope + " · " +
        ({running:"進行中", completed:"完成", failed:"未完成"}[review.state]), findings(review, review.result)));
    }
    wrap.append(demoDisclosure("評估版本與差異（" + history.length + "）", records));
  }
  return wrap;
}

function openReconsideration(record, trigger) {
  const dialog = element("dialog", undefined, "e-reconsider-dialog");
  dialog.setAttribute("aria-label","重新審查");
  const heading = element("h2","重新審查");
  const form = element("form", undefined, "exchange-rows");
  const reason = element("textarea");
  reason.required = true;
  reason.maxLength = 2000;
  const guidance = element("textarea");
  guidance.maxLength = 2400;
  const scope = element("select");
  for (const [value, label] of [["targeted","指定主張或核驗項目"],["full","完整重新評估"]]) {
    const item = element("option",label);
    item.value = value;
    scope.append(item);
  }
  const label = (name, control) => {
    const wrap = element("label", name);
    wrap.append(control);
    return wrap;
  };
  const field = element("fieldset");
  field.append(element("legend","選擇重審項目"));
  const values = new Map();
  const add = (id, name, group) => {
    const control = element("input");
    control.type = "checkbox";
    values.set(id, control);
    const row = element("label", undefined, "exchange-check");
    row.append(control, element("span", name));
    group.append(row);
  };
  for (const claim of record.srp.claims) add(claim.id, claim.statement, field);
  const checks = element("div");
  for (const [id, check] of new Map([...record.evaluation.checks, ...(record.supplemental_checks || [])].map(item => [item.id,item]))) {
    const name = check.title || check.scope || id;
    add(id, [name, check.claim, check.artifact].filter(Boolean).join(" · "), checks);
  }
  field.append(demoDisclosure("指定程式核驗項目", checks));
  scope.addEventListener("change", () => { field.hidden = field.disabled = scope.value === "full"; });
  const feedback = element("p", undefined, "exchange-notice");
  feedback.setAttribute("role","status");
  const actions = element("div", undefined, "e-repair-actions");
  const submit = element("button", "啟動重新審查","exchange-button");
  submit.type = "submit";
  actions.append(submit, exchangeButton("取消", () => dialog.close()));
  form.append(label("重審理由", reason), label("重審範圍", scope), field, label("額外查核指引（選填）", guidance),
    element("p","現行評分判準與人工決定繼續有效。若只缺官方分數，可先查詢或重試官方評分。","m-meta"),
    feedback, actions);
  dialog.append(heading, form);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const targets = scope.value === "full" ? [] : [...values].filter(([,control]) => control.checked).map(([id]) => id);
    if (scope.value === "targeted" && !targets.length) {
      feedback.textContent = "請選擇至少一項主張或核驗項目。";
      return;
    }
    submit.disabled = true;
    try {
      await exchangeReply("reconsider?" + new URLSearchParams({id:record.id}),
        {reason:reason.value.trim(), scope:scope.value, targets, guidance:guidance.value.trim()});
      location.reload();
    } catch (error) {
      feedback.textContent = error.message;
      submit.disabled = false;
    }
  });
  dialog.addEventListener("close", () => { dialog.remove(); trigger.focus(); }, {once:true});
  document.body.append(dialog);
  dialog.showModal();
}

function renderExternalEvaluation(result, evidenceLink, record) {
  const box = element("div", undefined, "exchange-evaluation");
  if (!evidenceLink) box.append(element("h3", "獨立評估"));
  if (!result.layers) box.append(element("p", result.summary));
  const KPIs = element("div", undefined, "demo-scores");
  for (const [position, layer] of (result.layers || []).entries()) {
    const score = element("div", undefined, "demo-score");
    score.append(element("span", layer.title), element("strong", layer.score == null ? "—" : layer.score + "／5"));
    if (layer.score != null) {
      const meter = element("meter", undefined, "formal-meter");
      meter.min = 0;
      meter.max = 5;
      meter.value = layer.score;
      meter.setAttribute("aria-label", layer.title + "，滿分 5");
      score.append(meter);
    }
    score.append(element("small", layer.scored + "／" + layer.total + " 項已評分"),
                 element("small", ["資料、產物及數值能核對到哪裡", "主張受到多少科研證據支持", "研究為前人的成果增加了什麼"][position]));
    KPIs.append(score);
  }
  if (result.layers) {
    const summary = element("section", undefined, "research-review-summary");
    summary.append(element("strong", "E 准入建議 · " + ({admit:"入庫", reject:"退回", request_material:"補件"}[result.recommendation] || "待評估")));
    if (record?.decision?.decision) summary.append(element("strong", "人類決定 · " +
        ({admit:"已准入", reject:"已退回", request_material:"等待補件", withdraw_material:"已撤回補件，待處置"}[record.decision.decision] || record.decision.decision)));
    summary.append(element("p", result.summary));
    box.append(KPIs, summary);
  }
  if (record && evidenceLink) {
    const claims = element("section", undefined, "research-claim-list");
    claims.append(element("h3", "核心主張與證據"));
    for (const claim of record.srp.claims) {
      const row = element("article", undefined, "research-claim-review");
      const receipts = [...(result.checks || []), ...(record.supplemental_checks || [])].filter(check => !check.id.startsWith("content:") &&
          (check.claim === claim.id || check.claims?.includes(claim.id) || check.id === "metric:" + claim.id));
      const related = (result.layers || []).flatMap(layer => layer.dimensions.filter(dim => dim.evidence.includes(claim.id) ||
          receipts.some(receipt => dim.evidence.includes(receipt.id))));
      const decisive = receipts.find(check => check.status === "inconsistent");
      const trusted = receipts.find(check => check.kind && !["aggregate","sandbox","author_auc"].includes(check.kind) && check.status === "confirmed");
      const partial = receipts.find(check => check.status === "partial" || (check.status === "confirmed" && !check.id.startsWith("content:")));
      const state = decisive || trusted || partial || receipts.find(check=>check.status==="insufficient");
      const history = record.verified_official_reference?.claim === claim.id ? record.verified_official_reference : null;
      const refreshed = receipts.map(check => record.kaggle_updates?.[check.id]).find(update => update?.outcome === "scored");
      const status = (history || refreshed) ? "有官方回執" : state ? ((state.claims?.length > 1 && state.kind === "aggregate") ?
        "關聯附件已做彙總核對" : researchCheckSummary(state)) : "尚無對應數值收據";
      const proof = element("div");
      row.append(element("p", status, "research-check-pill"), element("h4", claim.statement));
      if (Number.isFinite(claim.value)) row.append(element("p", (claim.metric || "作者回報") + " · " + claim.value, "m-meta"));
      if (claim.baseline) row.append(element("p", "比較基準 · " + claim.baseline, "m-meta"));
      if (state && (!state.claims || state.claims.length === 1) && Number.isFinite(state.actual)) row.append(element("p", "程式重算 · " + state.actual.toFixed(8)));
      if (receipts.length) {
        for (const check of receipts.filter(item => !item.claims || item.claims.length === 1)) {
          proof.append(demoDisclosure(check.title || "查看核驗收據", researchCheckDetails(check)));
        }
        if (receipts.some(item => item.claims?.length > 1)) {
          proof.append(element("p", "多條主張使用同一份附件。附件內部的重算收據可在程式核驗區查閱。", "m-meta"));
        }
      }
      if (history) proof.append(demoDisclosure("既存 Kaggle 官方回執", researchCheckDetails({
        ...history, scope:"平台已核對候選 SHA-256 與 Kaggle 官方紀錄。",
        limitations:"此回執為後來整理的展示證據，原 E 評估沿用當次材料及分數。"
      })));
      if (refreshed) proof.append(demoDisclosure("後續取得的官方回執", researchCheckDetails({
        official:refreshed, scope:"所列成績已對照同一封存候選的 SHA-256。"
      })));
      if (related.length) {
        const assessments = element("div");
        for (const dimension of related) assessments.append(element("p", dimension.reason));
        proof.append(demoDisclosure("E 的判讀", assessments));
      }
      const references = element("div", undefined, "h-evidence-links");
      row.append(evidenceLink(claim.id, "查看主張原文"));
      for (const ident of claim.evidence || []) references.append(evidenceLink("evidence:" + ident));
      proof.append(references);
      row.append(demoDisclosure("核驗收據、判讀與作者證據", proof));
      claims.append(row);
    }
    box.append(claims);
  }
  for (const layer of result.layers || []) {
    const group = element("div", undefined, "exchange-rules");
    const specs = result.rubric.layers.find(item => item.id === layer.id).dimensions;
    layer.dimensions.forEach((dim, i) => {
      const block = element("div", undefined, "exchange-dimension");
      block.append(element("h4", specs[i].title), element("p", (exchangeScores[dim.status] || dim.status) +
                           (dim.score == null ? "" : " · " + dim.score + " 分"), "m-meta"),
                   element("p", dim.reason), element("small", dim.limitation));
      if (dim.evidence.length) {
        const references = element("div", undefined, "h-evidence-links");
        references.append(element("span", "證據", "m-meta"));
        if (evidenceLink) references.append(...dim.evidence.map(id => evidenceLink(id)));
        else references.append(element("span", dim.evidence.join("、"), "m-meta"));
        block.append(references);
      }
      if (dim.score != null) block.append(element("p", "對應判準 " + specs[i].criteria[dim.score - 1], "m-meta"));
      group.append(block);
    });
    box.append(demoDisclosure("查看 " + layer.title + " 的理由與判準", group));
  }
  const checks = element("div", undefined, "research-machine-checks");
  const all = result.checks || [];
  if (record?.supplemental_checks?.length) {
    const supplementary = element("div", undefined, "research-machine-checks");
    supplementary.append(element("h3", "後續獨立核驗"), element("p", "原評分及人類治理沿用當時的材料。", "m-meta"));
    for (const check of record.supplemental_checks) {
      const contents = researchCheckDetails(check);
      if (evidenceLink) contents.append(evidenceLink(check.claim, "查看原主張"));
      supplementary.append(demoDisclosure(check.title + " · " + researchCheckSummary(check), contents));
    }
    box.append(supplementary);
  }
  if (record) for (const check of all.filter(item => item.kind === "kaggle" && item.id.startsWith("recipe:") && item.sha256 && (item.rows > 0 || item.official))) {
    box.append(officialRetry(record, check));
  }
  const integrity = all.filter(check => check.id.startsWith("content:"));
  const numeric = all.filter(check => !check.id.startsWith("content:"));
  if (integrity.length) {
    const verified = integrity.filter(check => check.status === "confirmed").length;
    const files = element("ul");
    for (const check of integrity) {
      const item = element("li");
      if (evidenceLink) item.append(evidenceLink(check.id));
      item.append(element("span", researchCheckSummary(check)));
      files.append(item);
    }
    checks.append(demoDisclosure("附件完整性 · " + verified + "／" + integrity.length, files));
  }
  for (const check of numeric) {
    const title = (check.title || check.scope || check.id) + " · " + researchCheckSummary(check);
    const detail = researchCheckDetails(check);
    if (evidenceLink) detail.append(evidenceLink(check.id));
    checks.append(demoDisclosure(title, detail));
  }
  if (all.some(check => check.status === "inconsistent")) {
    box.append(element("p", "存在核驗不一致的結果。處置前請展開程式核驗。", "exchange-notice"));
  }
  if (all.length) box.append(demoDisclosure("程式核驗及涵蓋範圍", checks));
  if (evidenceLink && result.knowledge) {
    const row = element("div", undefined, "h-evidence-links");
    row.append(element("strong", "E 建議保留的知識"));
    if (result.knowledge.length) row.append(...result.knowledge.map(id => evidenceLink(id)));
    else row.append(element("span", "本次沒有推薦的主張", "m-meta"));
    box.append(row);
  }
  return box;
}

function renderPaperEvidence(paper, destination) {
  if (!paper.overview) return;
  const position = element("section",undefined,"formal-research-overview");
  position.append(element("h3","研究定位"),element("p",paper.area,"m-meta"),
                  element("p",paper.overview.contribution));
  const tags = element("div",undefined,"formal-paper-tags");
  tags.append(...paper.tags.map(tag => element("span",tag,"formal-state")));
  position.append(tags);
  const findings = element("ul");
  findings.append(...paper.overview.findings.map(finding => element("li",finding)));
  position.append(findings);
  destination.append(position);
}

function appendPaperReferences(paper, destination) {
  const refs = element("div",undefined,"exchange-rules");
  for (const ref of paper.references || []) {
    const block = element("section",undefined,"exchange-dimension");
    block.append(element("h4",ref.id + " · " + ref.title),element("p",ref.source));
    if (ref.url) {
      const link = element("a","閱讀來源");
      const url = new URL(ref.url);
      link.href = url.href;
      link.rel = "noopener noreferrer";
      block.append(link);
    }
    refs.append(block);
  }
  if (refs.children.length) destination.append(demoDisclosure("引用來源",refs));
}

function appendMeasurements(values, block) {
  const table = element("table",undefined,"formal-measurements");
  table.append(element("caption","作者回報的比較 · " + values.unit));
  const rows = element("tbody");
  for (const item of values.values) {
    const row = element("tr");
    const label = element("th",item.label);
    label.scope = "row";
    row.append(label,element("td",String(item.value)));
    rows.append(row);
  }
  table.append(rows);
  const scroll = element("div",undefined,"formal-measurements-scroll");
  scroll.tabIndex=0;
  scroll.setAttribute("role","region");
  scroll.setAttribute("aria-label","作者回報的比較數值");
  scroll.append(table);
  block.append(scroll);
}

function paperEvidenceDisclosure(item) {
  const content = element("div");
  content.append(element("p",item.detail));
  const trace = [...item.references,...item.artifacts];
  if (trace.length) content.append(element("p","依據 " + trace.join("、"),"m-meta"));
  if (item.measurements) appendMeasurements(item.measurements,content);
  return demoDisclosure(item.id + " · " + item.title,content);
}

function renderExternalRecord(record) {
  const paper = record.srp;
  const box = element("div", undefined, "exchange-record");
  renderPaperEvidence(paper,box);
  box.append(element("p", paper.solutions.map(ref => ref.solution_id + " v" + ref.solution_revision).join("、"), "m-meta"));
  if (record.evaluation?.layers == null) box.append(element("p","研究評估 · 三層九維度待評估","m-meta"));
  box.append(element("p","研究版本 " + record.id.slice(0,8) + " · " +
    new Date(record.submitted_at).toLocaleDateString("zh-TW"),"m-meta"));
  if (record.submitted_by) box.append(element("p","提交者 " + record.submitted_by + " · 授權 " +
    record.research_direction,"m-meta"));
  if (humanCookieMode && record.state === "admitted") {
    box.append(element("p", paper.arm.abstract, "formal-abstract"));
    if (record.evaluation) {
      const evaluation = renderExternalEvaluation(record.evaluation);
      evaluation.id = "published-evaluation";
      box.append(evaluation);
    }
  }
  const changes = element("ul");
  const changeLabels = {retain:"保留",modify:"修改",replace:"替換",combine:"組合",extend:"延伸",add:"新增"};
  paper.changes.forEach(change => changes.append(element("li", change.piece_id + " · " +
    changeLabels[change.action] + " · " + change.description)));
  if (changes.children.length) box.append(demoDisclosure("人類知識關聯", changes));
  const arm = element("div", undefined, "exchange-arm");
  for (const [key, title] of Object.entries(exchangeArm)) {
    const chapter = element("section");
    chapter.append(element("h4", title), element("p", paper.arm[key]));
    arm.append(chapter);
  }
  for (const key of Object.keys(paper.arm).filter(key => !Object.hasOwn(exchangeArm, key))) {
    arm.append(element("h4", key), element("p", paper.arm[key]));
  }
  box.append(demoDisclosure("閱讀完整論文", arm));
  appendPaperReferences(paper,box);
  const claims = element("div", undefined, "exchange-rules");
  paper.claims.forEach(claim => {
    const block = element("div", undefined, "exchange-dimension");
    block.append(element("h4", claim.id + " " + claim.statement), element("p", claim.scope),
                 element("p", claim.limits, "m-meta"));
    if (claim.artifacts.length) block.append(element("p", "附件 " + claim.artifacts.join("、"), "m-meta"));
    for (const item of (paper.evidence || []).filter(item => claim.evidence?.includes(item.id)))
      block.append(paperEvidenceDisclosure(item));
    claims.append(block);
  });
  for (const item of (paper.evidence || []).filter(item => !paper.claims.some(claim => claim.evidence?.includes(item.id))))
    claims.append(paperEvidenceDisclosure(item));
  const manifest = element("section",undefined,"formal-artifact-manifest");
  if (paper.overview || paper.artifacts.length) manifest.append(element("h3","附件清單"));
  if (paper.overview && !paper.artifacts.length) manifest.append(element("p","此稿未交付附件。","m-meta"));
  for (const artifact of paper.artifacts) {
    const row = element("div", undefined, "exchange-row");
    row.append(element("strong", artifact.id + " " + artifact.name), element("small", artifact.purpose));
    if (record.artifact_downloads && !record.artifact_downloads.includes(artifact.id)) {
      row.append(element("span", "限授權存取", "m-meta"));
      manifest.append(row);
      continue;
    }
    const endpoint = "/api/h/research/artifact?" + new URLSearchParams({id:record.id, artifact:artifact.id});
    const raster = /\.(png|jpe?g|webp)$/i.exec(artifact.name);
    if (artifact.kind === "figure" && raster && artifact.bytes <= 8 * 1024 * 1024) {
      row.append(exchangeButton("預覽圖形",async event => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const response = await reviewFetch(endpoint);
          if (!response.ok) throw new Error("目前無法讀取此圖。");
          const extension = raster[1].toLowerCase();
          const mime = "image/" + (extension === "jpg" ? "jpeg" : extension);
          const url = URL.createObjectURL(new Blob([await response.arrayBuffer()],{type:mime}));
          const figure = element("figure",undefined,"formal-artifact-figure");
          const picture = element("img");
          picture.alt = artifact.purpose;
          picture.addEventListener("load",() => URL.revokeObjectURL(url),{once:true});
          picture.addEventListener("error",() => {
            URL.revokeObjectURL(url);
            figure.replaceChildren(element("p","無法顯示此圖檔。","exchange-notice"));
          },{once:true});
          picture.src = url;
          figure.append(picture,element("figcaption",artifact.purpose));
          row.after(figure);
        } catch (error) {
          row.append(element("small",error.message,"exchange-notice"));
          button.disabled = false;
        }
      }));
    }
    row.append(exchangeButton("下載", async event => {
      const button = event.target;
      button.disabled = true;
      try {
        const large = artifact.bytes > 32 * 1024 * 1024;
        if (large && !window.showSaveFilePicker) throw new Error("這份大型附件需使用支援串流下載的瀏覽器。");
        const target = large ? await showSaveFilePicker({suggestedName:artifact.name}) : null;
        const response = await reviewFetch(endpoint);
        if (!response.ok) throw new Error("目前無法下載此附件。");
        if (target) {
          await response.body.pipeTo(await target.createWritable());
        } else {
          const url = URL.createObjectURL(await response.blob());
          const link = document.createElement("a");
          link.href = url;
          link.download = artifact.name;
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        }
      } catch (error) {
        if (error.name !== "AbortError") row.append(element("small", error.message, "exchange-notice"));
      } finally {
        button.disabled = false;
      }
    }));
    manifest.append(row);
  }
  if (manifest.children.length) claims.append(manifest);
  box.append(demoDisclosure("研究主張與附件", claims));
  if (record.evaluation && !(humanCookieMode && record.state === "admitted")) box.append(renderExternalEvaluation(record.evaluation));
  if (record.decision?.reason) box.append(element("p", "人工處置 " + record.decision.reason, "exchange-notice"));
  return box;
}

function externalDecision(record, onUpdate) {
  const wrapper = element("div", undefined, "exchange-action");
  if (!hasHumanAdmin()) return wrapper;
  const status = element("p", undefined, "exchange-notice");
  if (["queued","interrupted"].includes(record.state)) {
    wrapper.append(exchangeButton(record.state === "queued" ? "啟動獨立評估" : "重新評估", async event => {
      const button = event.target;
      button.disabled = true;
      try {
        await exchangeReply("evaluate?id=" + record.id, {});
        status.textContent = "已開始獨立評估。";
        await onUpdate();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    }), status);
    return wrapper;
  }
  const choices = {ready:[["admit","准入"],["request_material","要求補件"],["reject","移至垃圾桶"]],
                   needs_material:[["withdraw_material","撤回補件"]],
                   rejected:[["restore","還原至待處置"]], admitted:[["reopen","重新覆核"]]}[record.state];
  if (record.state === "superseded") {
    wrapper.append(element("p","研究員已提交新版。請在新版處理，原補件紀錄會保留。","exchange-notice"));
  }
  if (!choices) return wrapper;
  if (record.state === "needs_material")
    wrapper.append(element("p","平台尚未收到新版。若研究員正在準備補件，撤回後將無法沿用此補件要求提交；若新版已送出，請改在新版處理。","m-meta"));
  const notes = element("textarea");
  notes.setAttribute("aria-label", "人工處置理由");
  notes.placeholder = "填寫處置依據";
  const boxes = element("div", undefined, "exchange-rows");
  const selected = record.srp.claims.map(claim => {
    const check = element("input");
    check.type = "checkbox";
    const item = element("label", undefined, "exchange-check");
    item.append(check, element("span", claim.id + " " + claim.statement));
    boxes.append(item);
    return [claim.id, check];
  });
  wrapper.append(notes);
  const inherit = element("input");
  inherit.type = "checkbox";
  const cloud = element("input");
  cloud.type = "checkbox";
  const reuse = [];
  if (record.state === "ready") {
    wrapper.append(demoDisclosure("選擇可進 M 的主張", boxes));
    if (humanCookieMode) {
      const cloudScope = element("label",undefined,"exchange-check");
      cloudScope.append(cloud,element("span","此論文與評估已獲准放入登入者的雲端閱讀快照"));
      wrapper.append(demoDisclosure("雲端閱讀授權",cloudScope));
    }
    const sharing = record.srp.sharing;
    if (humanCookieMode && sharing?.research) {
      const options = element("div", undefined, "exchange-rows");
      const label = element("label", undefined, "exchange-check");
      label.append(inherit, element("span", "允許其他已授權的 Agent 繼承此論文"));
      options.append(label);
      for (const artifact of record.srp.artifacts.filter(item => sharing.artifacts.includes(item.id))) {
        const check = element("input");
        check.type = "checkbox";
        check.disabled = true;
        const row = element("label", undefined, "exchange-check");
        row.append(check, element("span", artifact.name));
        options.append(row);
        reuse.push([artifact.id, check]);
      }
      inherit.addEventListener("change", () => reuse.forEach(([,check]) => { check.disabled = !inherit.checked; }));
      wrapper.append(demoDisclosure("作者同意的繼承範圍", options));
    }
  }
  for (const [decision, title] of choices) {
    wrapper.append(exchangeButton(title, async event => {
      const button = event.currentTarget;
      try {
        if (!notes.value.trim()) throw new Error("請先填寫處置理由。");
        if (!confirm(decision === "withdraw_material" ?
          "確認撤回補件？原決定會保留，研究將回到待處置。" : "確認「" + title + "」？")) return;
        button.disabled = true;
        const reading = humanCookieMode && decision === "admit" && inherit.checked;
        await exchangeReply("decision?id=" + record.id, {decision, reason:notes.value.trim(),
          knowledge:decision === "admit" ? selected.filter(([,check]) => check.checked).map(([id]) => id) : [],
          ...(reading ? {inherit_research:true, reuse:reuse.filter(([,check]) => check.checked).map(([id]) => id)} : {}),
          ...(cloud.checked && decision === "admit" ? {cloud_snapshot:true} : {})});
        await onUpdate();
      } catch (error) {
        status.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    }));
  }
  wrapper.append(status);
  return wrapper;
}

function exchangeResearchList(root, records, onUpdate) {
  const list = element("div", undefined, "exchange-rows");
  for (const summary of records) {
    const row = element("details", undefined, "exchange-item");
    const head = element("summary", undefined, "exchange-summary");
    head.append(element("strong", summary.title), element("span", exchangeStates[summary.state], "exchange-state"));
    const target = element("div");
    row.append(head, target);
    row.addEventListener("toggle", async () => {
      if (!row.open) return;
      target.textContent = "讀取研究紀錄中…";
      try {
        const record = await exchangeReply("record?id=" + encodeURIComponent(summary.id));
        target.replaceChildren(renderExternalRecord(record), externalDecision(record, onUpdate));
      } catch (error) {
        target.textContent = error.message;
      }
    });
    list.append(row);
  }
  root.append(list);
}

async function mountExchange(page) {
  const outer = page === "library" ? get("research-library") : get("me-page");
  outer.querySelector(".exchange-home")?.remove();
  const self = await reviewFetch("/api/h/session");
  if (!self.ok || !(await self.json()).role) return;
  const root = element("div", undefined, "exchange-home");
  const reload = () => mountExchange(page);
  try {
    const records = await exchangeReply("records");
    if (page === "library") {
      const badge = get("library-trash-count");
      const original = Number(badge.dataset.historyCount ?? badge.textContent);
      badge.dataset.historyCount = String(original);
      badge.textContent = String(original + records.trash.length);
      get("library-trash").setAttribute("aria-label", "垃圾桶，" + badge.textContent + " 篇論文");
      const catalog = await readSolutionCatalog("solutions");
      root.append(renderConnections(catalog, records.connections));
      const status = exchangePanel("評估佇列");
      const link = element("a", records.queue.length + " 份待處置研究 →", "exchange-link");
      link.href = "/?view=evolution#external-queue";
      status.append(link);
      root.append(status);
      if (records.admitted.length) {
        const admitted = exchangePanel("已准入研究");
        exchangeResearchList(admitted, records.admitted, reload);
        root.append(admitted);
      }
      get("library-filters").before(root);
      return;
    }
    const panel = exchangePanel(page === "queue" ? "評估佇列" : "科研交換退件");
    panel.id = page === "queue" ? "external-queue" : "external-rejected";
    const entries = page === "queue" ? records.queue : records.trash;
    if (page === "queue") {
      panel.append(exchangeButton("更新狀態", reload), renderRubric(await exchangeReply("rubric")));
    }
    if (entries.length) exchangeResearchList(panel, entries, reload);
    else panel.append(element("p", page === "queue" ? "目前沒有待處置研究。" : "目前沒有退件。", "m-meta"));
    root.append(panel);
    outer.prepend(root);
    if (location.hash === "#external-queue") panel.scrollIntoView({block:"start"});
  } catch (error) {
    root.append(element("p", error.message, "exchange-notice"));
    outer.prepend(root);
  }
}
