export const $ = (selector, node = document) => node.querySelector(selector);
export const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (s) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[s],
  );
export const state = { cfg: null, run: null, page: "overview", search: "", filter: "all" };
export const pages = {
  overview: ["运行概览", "home"],
  trackers: ["Tracker 管理", "links"],
  sources: ["Hosts 订阅", "globe"],
  clients: ["下载器", "drive"],
  hosts: ["Hosts 文件", "file"],
  settings: ["定时与测速", "clock"],
  logs: ["系统日志", "terminal"],
  account: ["账户设置", "user"],
};
export const kinds = {
  sources: "更新订阅",
  speed: "IP 优选",
  import: "导入 Tracker",
  all: "全部更新",
  apply: "应用配置",
  update: "检查 Tracker",
  resume: "恢复自动写入",
};
const paths = {
  home: "M3 3h7v8H3ZM14 3h7v5h-7ZM3 15h7v6H3ZM14 12h7v9h-7Z",
  links: "M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-2 2 M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l2-2",
  globe: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M2 12h20M12 2c6 6 6 14 0 20-6-6-6-14 0-20Z",
  drive: "m3 13 3-9h12l3 9M3 13h18v7H3ZM6 16.5h.2m3 0h.2",
  file: "M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6m-6 4h6",
  clock: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M12 6v6l4 2",
  terminal: "M3 4h18v16H3Zm4 5 3 3-3 3m6 0h4",
  user: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0",
  refresh: "M20 4v6h-6M4 20v-6h6m10-4a8 8 0 0 0-15-2m-1 6a8 8 0 0 0 15 2",
  logout: "M10 4H4v16h6m5-13 5 5-5 5m-6-5h11",
  plus: "M12 5v14M5 12h14",
  close: "m6 6 12 12M18 6 6 18",
  play: "m6 4 13 8-13 8Z",
  up: "m6 14 6-6 6 6",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  down: "M12 3v11m-5-5 5 5 5-5M4 16v4h16v-4",
  heart: "M2 12h5l3-7 4 14 3-7h5",
  check: "m4 13 5 5L20 6",
  shield: "m12 2 8 3v6c0 6-5 9-8 11-3-2-8-5-8-11V5Zm-4 10 3 3 5-6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  edit: "M4 20v-4L17 3l4 4L8 20zm10-14 4 4",
  trash: "M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7",
  speed: "M3 18a10 10 0 1 1 18 0M12 14l5-6M6 18h12",
  copy: "M9 9h12v12H9ZM5 15H3V3h12v2",
  info: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M12 11v6m0-10v.4",
  warning: "M12 3 2 21h20ZM12 9v5m0 3v.2",
  pause: "M8 5v14M16 5v14",
};
export const icon = (name) =>
  `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[name] || ""}"/></svg>`;
export function button(text, action, iconName = "", cls = "", id = "") {
  return `<button type="button" class="${cls}" data-action="${action}" data-id="${esc(id)}">${iconName ? icon(iconName) : ""}${esc(text)}</button>`;
}
export function control(text, action, symbol, id, extra = "") {
  return `<button type="button" class="icon-button ${extra}" data-action="${action}" data-id="${esc(id)}"
     aria-label="${esc(text)}" title="${esc(text)}">${icon(symbol)}</button>`;
}
export const pill = (label, tone = "neutral") => `<span class="pill ${tone}">${esc(label)}</span>`;
export const when = (seconds, full = false) =>
  seconds
    ? new Intl.DateTimeFormat("zh-CN", {
        ...(full ? { year: "numeric" } : {}),
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
        timeZone: state.run?.scheduler.timezone,
      }).format(new Date(seconds * 1000))
    : "—";
export function toggle(action, id, enable, label) {
  return `<button role="switch" type="button" class="toggle" aria-label="${esc(label)}" aria-checked="${!!enable}"
    data-action="${action}" data-id="${esc(id)}"></button>`;
}
export function field(label, name, value = "", opts = {}) {
  const { type = "text", hint = "", placeholder = "", optional = false, attrs = "" } = opts;
  const common = `name="${name}" placeholder="${esc(placeholder)}" ${optional ? "" : "required"} ${attrs}`;
  const content =
    type === "textarea"
      ? `<textarea ${common}>${esc(value)}</textarea>`
      : `<input type="${type}" value="${esc(value)}" ${common}>`;
  return `<label>${esc(label)}${content}${hint ? `<small>${esc(hint)}</small>` : ""}</label>`;
}
export const check = (name, label, on) =>
  `<label class="choice"><input type="checkbox" name="${name}" ${on ? "checked" : ""}>${esc(label)}</label>`;
export function options(label, name, choices, active) {
  return `<label>${esc(label)}<select name="${name}">${Object.entries(choices)
    .map(([v, text]) => `<option value="${esc(v)}" ${v === active ? "selected" : ""}>${esc(text)}</option>`)
    .join("")}</select></label>`;
}

export async function api(path, method = "GET", data) {
  const res = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-PTA-Request": "1" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (res.status === 401) {
    location.replace("/login");
    throw new Error("请先登录");
  }
  const obj = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(obj.detail || `请求失败 (HTTP ${res.status})`);
  return obj;
}

let timer;
export function toast(text, error = false) {
  const note = $("#toast");
  note.hidden = false;
  note.classList.toggle("bad", error);
  note.textContent = text;
  clearTimeout(timer);
  timer = setTimeout(
    () => {
      note.hidden = true;
    },
    error ? 6500 : 3600,
  );
}

export function dialog(title, content, submit, confirmLabel = "保存", extra = "", danger = false) {
  const el = $("#modal");
  el.innerHTML = `<form id="modal-form">
    <div class="modal-head"><h2 id="dialog-title">${esc(title)}</h2>${control("关闭", "cancel", "close", "")}</div>
    <div class="modal-body">${content}<p id="form-status" role="status" hidden></p></div>
    <div class="modal-foot">${extra}<span class="grow"></span>
      ${button("取消", "cancel")}<button type="submit" class="${danger ? "destructive" : "primary"}">${esc(confirmLabel)}</button>
    </div></form>`;
  if (!el.open) el.showModal();
  const form = $("#modal-form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const save = $("button[type=submit]", form);
    const error = $("#form-status");
    error.hidden = true;
    save.disabled = true;
    try {
      await submit(Object.fromEntries(new FormData(form)));
      el.close();
    } catch (err) {
      error.hidden = false;
      error.className = "error";
      error.textContent = err.message;
    } finally {
      save.disabled = false;
    }
  });
  return form;
}
export function confirmAction(title, description, submit, label, danger = true) {
  dialog(title, `<p class="description">${esc(description)}</p>`, submit, label, "", danger);
}
