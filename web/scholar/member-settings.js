"use strict";

async function renderMemberSettings(container, refresh) {
  if (humanCloud || !hasHumanAdmin()) {
    container.append(formalHeading("研究成員權限", "請使用本機管理者帳號管理成員。"));
    return;
  }
  const listing = await exchangeReply("members");
  const page = element("section", undefined, "formal-connect member-panel");
  const form = element("form", undefined, "member-form");
  const rows = element("div", undefined, "member-rows");
  const actions = element("div", undefined, "member-actions");
  const message = element("p", "", "m-meta");
  message.setAttribute("role", "status");
  const submit = element("button", "儲存權限", "exchange-primary");
  submit.type = "submit";
  submit.disabled = true;
  const members = listing.members.map(member => {
    const row = element("label", undefined, "member-row");
    const name = element("span", undefined, "member-name");
    name.append(element("strong", member.username), element("small",
      member.username === listing.current ? "目前帳號 · 管理者" :
      member.role === "admin" ? "管理者" : "一般研究員"));
    const check = element("input");
    check.type = "checkbox";
    check.checked = member.role === "admin";
    check.disabled = member.username === listing.current;
    check.setAttribute("aria-label", member.username + " 管理者");
    const choice = element("span", undefined, "member-choice");
    choice.append(check, element("span", "管理者"));
    row.append(name, choice);
    rows.append(row);
    return {check, member};
  });
  const pending = () => members.filter(({check,member}) => !check.disabled && check.checked !== (member.role === "admin"));
  form.addEventListener("change", () => { submit.disabled = !pending().length; });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const changes = pending().map(({check,member}) => ({username:member.username, previous:member.role, admin:check.checked}));
    if (!changes.length || !confirm("確定儲存 " + changes.length + " 筆變更？生效後會影響本機與 Azure 的管理操作。")) return;
    submit.disabled = true;
    try {
      await exchangeReply("members", {changes});
      await refresh();
      const notice = container.querySelector(".member-actions [role=status]");
      if (notice) notice.textContent = "已更新本機與 Azure 權限。";
    } catch (error) {
      message.textContent = error.message;
      submit.disabled = false;
    }
  });
  actions.append(submit, message);
  form.append(rows, actions);
  page.append(form);
  if (listing.recent_changes.length) {
    const entries = element("ol", undefined, "member-audit");
    for (const item of listing.recent_changes) {
      const row = element("li");
      row.append(element("span", item.actor + (item.after === "admin" ? " 授予 " : " 撤銷 ") + item.member + " 的管理權限"),
                 element("time", new Date(item.at * 1000).toLocaleString("zh-TW")));
      entries.append(row);
    }
    page.append(demoDisclosure("最近的權限變更", entries));
  }
  container.append(formalHeading("研究成員權限", "管理者可審查及處置研究，並取得已授權發佈的開發資源。"), page);
}

async function renderRemoteDevelopment(container) {
  const panel = element("section", undefined, "formal-connect member-panel");
  panel.append(element("h2", "已發佈的開發資源"));
  try {
    const data = await exchangeReply("development");
    if (!data.files.length) {
      panel.append(element("p", "目前沒有發佈給這個帳號的開發資源。", "m-meta"));
    }
    for (const file of data.files) {
      const row = element("div", undefined, "member-download");
      const version = element("span", file.version + " · " + file.bytes.toLocaleString("zh-TW") + " 位元組", "m-meta");
      const url = "/api/h/research/development?" + new URLSearchParams({id:file.id,version:file.version});
      const link = formalLink("下載 " + file.name, url);
      const digest = element("code", file.sha256);
      row.append(link, version, demoDisclosure("查對 SHA-256", digest));
      panel.append(row);
    }
  } catch (error) {
    panel.append(element("p", error.message, "exchange-notice"));
  }
  container.append(panel);
}
