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
export const state = {
  cfg: null,
  run: null,
  page: "overview",
  search: "",
  filter: "all",
  sourceFilter: "all",
  sourceQuery: "",
  logQuery: "",
  hostQuery: "",
};
export const pages = {
  overview: ["运行概览", "home"],
  trackers: ["Tracker 管理", "links"],
  sources: ["Hosts 订阅", "globe"],
  clients: ["下载器", "drive"],
  hosts: ["Hosts 文件", "file"],
  settings: ["定时与测速", "tune"],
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
  home: "M5 3h3q2 0 2 2v4q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM16 3h3q2 0 2 2v1q0 2-2 2h-3q-2 0-2-2V5q0-2 2-2ZM5 15h3q2 0 2 2v2q0 2-2 2H5q-2 0-2-2v-2q0-2 2-2ZM16 12h3q2 0 2 2v5q0 2-2 2h-3q-2 0-2-2v-5q0-2 2-2Z",
  sidebar: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM9 3v18",
  menu: "M3 5h18M3 12h18M3 19h18",
  lock: "M5 10h14v11H5ZM8 10V7a4 4 0 0 1 8 0v3m-4 4v3",
  eye: "M2 12q10-15 20 0-10 15-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  hide: "M3 3l18 18M10 5q7-1 12 7l-3 4M6 6q-2 2-4 6 6 9 14 6M10 10a3 3 0 0 0 4 4",
  more: "m6 9 6 6 6-6",
  next: "m9 5 7 7-7 7",
  timeline: "M3 12a9 9 0 1 0 2-6L3 9m0-5v5h5m4-2v5l3 2",
  cloud: "M7 18a5 5 0 1 1 0-10 6 6 0 0 1 11 2 4 4 0 1 1 0 8ZM8 14l3-3m-1 4 4-4m-1 4 3-3",
  film: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM7 3v18m10-18v18M3 8h4m10 0h4M3 16h4m10 0h4M7 12h10",
  code: "m7 7-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  rss: "M4 5a15 15 0 0 1 15 15M4 11a9 9 0 0 1 9 9m-6-1.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
  layers: "m2 7 10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5",
  tune: "M3 7h3m6 0h9M3 17h9m6 0h3M12 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  calendar: "M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3ZM7 3v4m10-4v4M3 10h18m-13 4h2m4 0h2m-8 3h2",
  bolt: "M13 2 4 14h7l-1 8 10-12h-8z",
  tick: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM8 12l3 3 5-6",
  sync: "M5 8H2l3-4 3 4H5a8 8 0 0 1 15 2M19 16h3l-3 4-3-4h3a8 8 0 0 1-15-2",
  alert: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 7v6m0 4v-.4",
  preview: "M5 4h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM12 17v4m-4 0h8",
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
export const addressText = (ip) => esc(ip).replace(/:+/g, "$&<wbr>");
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

export const run = (kind, label = kinds[kind], cls = "") =>
  button(label, "run", { speed: "speed", import: "down", all: "bolt" }[kind] || "refresh", cls, kind);
export const panel = (title, content, right = "", classes = "", symbol = "") =>
  `<section class="panel ${classes}"><div class="panel-head"><h2>${symbol ? icon(symbol) : ""}${esc(title)}</h2>${right}</div>${content}</section>`;
export const empty = (symbol, heading, hint, action = "") =>
  `<div class="empty"><div class="empty-icon">${icon(symbol)}</div><h3>${esc(heading)}</h3><p>${esc(hint)}</p>${action}</div>`;
export const table = (heads, rows, cls = "") =>
  `<div class="table-wrap ${cls}"><table><thead><tr>${heads.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
export const health = (status) => {
  const [name, tone] = {
    healthy: ["正常", "good"],
    disabled: ["已停用"],
    cached: ["使用缓存", "warn"],
    partial: ["部分可用", "warn"],
    failed: ["不可用", "bad"],
    expired: ["已过期", "bad"],
  }[status] || ["待检查"];
  return pill(name, tone);
};
export const sourceIcon = (profile) => {
  const [name, color] = { github: ["code", "ink"], tmdb: ["film", "blue"], both: ["layers", "purple"] }[
    profile
  ] || ["rss", "amber"];
  return `<span class="symbol ${color}">${icon(name)}</span>`;
};
export function sourceRows() {
  return state.cfg.hosts_sources.map((item) => ({
    item,
    result: state.run.sources[item.id] || { status: "pending" },
  }));
}
export const hasAlert = ({ item, result }) =>
  item.enable && ["cached", "partial", "failed", "expired"].includes(result.status);
export const jump = (page, text) => `<a class="jump" href="#${page}">${esc(text)}${icon("next")}</a>`;
export function atTime(seconds) {
  if (!seconds) return "—";
  const timeZone = state.run.scheduler.timezone;
  const clock = new Intl.DateTimeFormat("zh-CN", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const now = Date.now(),
    stamp = seconds * 1000;
  const dayText = day.format(stamp);
  const label =
    dayText === day.format(now)
      ? "今天"
      : dayText === day.format(now + 86400000)
        ? "明天"
        : dayText === day.format(now - 86400000)
          ? "昨天"
          : "";
  return label ? label + " " + clock.format(stamp) : when(seconds);
}
export const stamp = (seconds) =>
  seconds
    ? `<time datetime="${new Date(seconds * 1000).toISOString()}" title="${esc(when(seconds, true))}">${esc(atTime(seconds))}</time>`
    : "—";
