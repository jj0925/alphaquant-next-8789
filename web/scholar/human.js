"use strict";

const humanKey = "alphaquant-h-session";
const legacyKey = "alphaquant-local-review-key";
let humanLoginEnabled = false;
let humanCookieMode = false;
let humanCloud = false;
let humanBackendOnline = true;
let humanUsername = "";
const humanEpoch = "alphaquant-h-auth-change";
let humanRole = null;
let humanMode = "login";
let canSetUpAdmin = false;

const humanForms = {
  login: {title:"登入研究空間", action:"登入", route:"session"},
  register: {title:"註冊帳號", action:"註冊", route:"register"},
  setup: {title:"首次設定管理者", action:"建立管理者帳號", route:"setup"},
  reading: {title:"私人閱讀授權", action:"儲存", route:"reading"},
};

function reviewFetch(path, options = {}) {
  const session = localStorage.getItem(humanKey);
  const legacy = sessionStorage.getItem(legacyKey);
  const auth = humanCookieMode ? {} : session ? {"X-AlphaQuant-Session":session}
    : legacy ? {Authorization:"Bearer "+legacy} : {};
  const request = new URL(path, location.origin);
  if (request.origin !== location.origin) throw new Error("研究服務網址無效。");
  return fetch(request, {...options, headers:{...auth, ...options.headers}, cache:"no-store", redirect:"error"});
}

function hasHumanAdmin() {
  return humanRole === "admin";
}

function showHumanForm(mode) {
  humanMode = mode;
  const dialog = get("human-dialog");
  const form = get("human-form");
  const password = get("human-password");
  const setupCode = get("human-code");
  form.reset();
  get("human-status").textContent = "";
  get("human-dialog-title").textContent = humanForms[mode].title;
  get("human-submit").textContent = humanForms[mode].action;
  get("human-submit").disabled = false;
  get("human-setup-link").hidden = !canSetUpAdmin || mode !== "login";
  get("human-password-fields").hidden = mode === "reading";
  get("human-password-help").hidden = mode === "login";
  password.disabled = mode === "reading";
  password.minLength = mode === "login" ? 1 : 12;
  password.autocomplete = mode === "login" ? "current-password" : "new-password";
  get("human-setup-fields").hidden = mode !== "setup";
  setupCode.disabled = mode !== "setup";
  get("human-reading-fields").hidden = mode !== "reading";
  if (!dialog.open) dialog.showModal();
  get("human-username").focus();
}

function loginNotice(message) {
  const notice = element("p", undefined, "library-access");
  notice.append(document.createTextNode(message));
  if (humanLoginEnabled && !humanRole) {
    const button = element("button", "登入", "me-button");
    button.type = "button";
    button.addEventListener("click", () => showHumanForm("login"));
    notice.append(button);
  }
  return notice;
}

async function cloudIndicator(latest) {
  const notice = get("cloud-status");
  notice.hidden = !humanCloud;
  if (!humanCloud) return;
  if (!latest) {
    try {
      const response = await reviewFetch("/api/cloud/meta");
      if (response.ok) latest = (await response.json()).last_sync;
    } catch {
      latest = null;
    }
  }
  notice.dataset.offline = String(!humanBackendOnline);
  notice.textContent = humanBackendOnline ? "後端已連線" : "後端離線，閱讀模式";
  if (latest) notice.textContent += " · 最後同步 " + new Date(latest).toLocaleString("zh-TW");
}

async function initHumanLogin() {
  let status;
  try {
    const response = await reviewFetch("/api/h/session");
    if (!response.ok) return;
    status = await response.json();
  } catch {
    return;
  }
  humanLoginEnabled = true;
  document.body.toggleAttribute("data-presentation",status.presentation===true);
  humanCookieMode = status.session_mode === "cookie";
  humanUsername = status.username || "";
  humanRole = status.role;
  humanCloud = status.cloud === true;
  humanBackendOnline = status.backend_online !== false;
  if (humanCloud) {
    void cloudIndicator(status.last_sync);
    setInterval(async () => {
      try {
        const response = await reviewFetch("/api/h/session");
        if (!response.ok) return;
        const refreshed = await response.json();
        if ((refreshed.backend_online !== false) !== humanBackendOnline || refreshed.role !== humanRole) {
          location.reload();
        } else {
          void cloudIndicator(refreshed.last_sync);
        }
      } catch {
        // Endpoint reachability will be checked again during the next interval.
      }
    },30000);
  }
  if (humanCookieMode) {
    localStorage.removeItem(humanKey);
    sessionStorage.removeItem(legacyKey);
  }
  canSetUpAdmin = status.setup_available;
  if (!humanRole && localStorage.getItem(humanKey)) localStorage.removeItem(humanKey);
  get("human-toolbar").hidden = false;
  get("human-sign-in").hidden = !!humanRole || !humanBackendOnline;
  get("human-sign-up").hidden = !!humanRole || !humanBackendOnline;
  get("human-sign-out").hidden = !humanRole;
  get("human-reading").hidden = humanCookieMode || !hasHumanAdmin();
  get("human-workspace").hidden = !(humanCookieMode && humanRole && humanBackendOnline);
  const members = get("human-members");
  if (members) members.hidden = !(humanCookieMode && hasHumanAdmin() && !humanCloud && humanBackendOnline);
  if (humanCookieMode) get("human-role").hidden = true;
  const badge = get("human-role");
  badge.textContent = hasHumanAdmin() ? "管理者" : humanRole ? "一般使用者" : "";
  badge.title = status.username || "";
  for (const [id, mode] of [["human-sign-in","login"],["human-sign-up","register"],
                           ["human-setup-link","setup"],["human-reading","reading"]]) {
    get(id).addEventListener("click", () => showHumanForm(mode));
  }
  get("human-close").addEventListener("click", () => get("human-dialog").close());
  get("human-dialog").addEventListener("close", () => get("human-form").reset());
  get("human-form").addEventListener("input", () => { get("human-status").textContent = ""; });
  window.addEventListener("storage", event => {
    if (event.key === (humanCookieMode ? humanEpoch : humanKey)) location.reload();
  });
  const signOut = get("human-sign-out");
  signOut.addEventListener("click", async () => {
    signOut.disabled = true;
    try {
      const response = await reviewFetch("/api/h/logout", {method:"POST"});
      if (!response.ok) throw new Error();
      sessionStorage.removeItem(legacyKey);
      localStorage.removeItem(humanKey);
      if (humanCookieMode) {
        localStorage.setItem(humanEpoch, String(Date.now()));
        location.assign("/");
      } else location.reload();
    } catch {
      window.alert("登出未完成，請再試一次。");
      signOut.disabled = false;
    }
  });

  get("human-form").addEventListener("submit", async event => {
    event.preventDefault();
    const mode = humanMode;
    const submit = get("human-submit");
    const feedback = get("human-status");
    const data = {username:get("human-username").value};
    if (mode === "reading") {
      data.enabled = get("human-reading-choice").value === "enable";
    } else {
      data.password = get("human-password").value;
      if (mode === "setup") data.bootstrap_code = get("human-code").value.trim();
    }
    feedback.textContent = "";
    submit.disabled = true;
    try {
      const reply = await reviewFetch("/api/h/" + humanForms[mode].route,
        {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
      if (!reply.headers.get("content-type")?.includes("application/json")) throw new Error("目前無法完成操作。");
      const result = await reply.json();
      if (!reply.ok) throw new Error(result.error || "目前無法完成操作。");
      if (mode === "reading") {
        feedback.textContent = data.enabled ? "已開放私人閱讀。" : "已收回私人閱讀。";
      } else {
        get("human-form").reset();
        sessionStorage.removeItem(legacyKey);
        if (humanCookieMode) localStorage.setItem(humanEpoch, String(Date.now()));
        else localStorage.setItem(humanKey, result.session);
        location.reload();
      }
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
}

