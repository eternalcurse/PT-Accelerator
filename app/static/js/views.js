import {
  $,
  addressText,
  api,
  button,
  check,
  control,
  esc,
  field,
  icon,
  kinds,
  pages,
  pill,
  state,
  toggle,
  empty,
  jump,
  run,
  panel,
  table,
  hasAlert,
  health,
  sourceIcon,
  sourceRows,
  stamp,
} from "./ui.js";
import { overview, updateActivity } from "./dashboard.js";

export function shell() {
  $("#nav").innerHTML = Object.entries(pages)
    .map(
      ([id, [label, symbol]], i) =>
        (i === 0 ? "<p>工作台</p>" : i === 4 ? "<p>系统管理</p>" : "") +
        `<a href="#${id}" title="${label}" aria-label="${label}">${icon(symbol)}<span>${label}</span></a>`,
    )
    .join("");
  $("#menu").innerHTML = icon("menu");
  $("#drawer-close").innerHTML = icon("close");
  $("#refresh").innerHTML = icon("refresh");
  $("#logout").innerHTML = icon("logout") + "退出登录";
  $("#profile-edit").innerHTML = icon("user") + "账户设置";
}

export function header() {
  const { cfg, run: status, page } = state;
  document.body.dataset.page = page;
  const title = pages[page][0];
  document.title = title + " · PT-Accelerator";
  $("#crumb").textContent = title;
  const username = cfg.auth.username;
  $("#identity").setAttribute("aria-label", username + " 的账户菜单");
  $("#identity").innerHTML =
    `<span class="avatar" aria-hidden="true" data-initial="${esc(Array.from(username)[0]?.toUpperCase())}"></span><span>${esc(username)}</span>${icon("more")}`;
  $("#version").textContent = "PT-Accelerator  v" + cfg.version;
  $("#service-state").innerHTML =
    `<i class="dot ${status.scheduler.running ? "" : "off"}"></i><span>${status.scheduler.running ? "调度器运行中" : "调度器已暂停"}</span>`;
  $("#mode").innerHTML = status.hosts.preview
    ? `<a class="preview" href="#hosts" title="仅写入配置目录中的 preview.hosts">${icon("preview")}预览模式</a>`
    : "";
  for (const a of $("#nav").querySelectorAll("a")) {
    if (a.hash === "#" + page) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  const actions = {
    trackers:
      button("白名单", "whitelist", "shield") +
      run("import") +
      button("添加 Tracker", "tracker-add", "plus", "primary"),
    sources: run("sources") + button("添加订阅", "source-edit", "plus", "primary"),
    clients: run("import") + button("添加下载器", "client-edit", "plus", "primary"),
    hosts: button("恢复备份", "recover", "timeline") + button("固定记录", "custom", "edit", "primary"),
    logs: button("复制日志", "copy", "copy") + button("刷新日志", "refresh", "refresh", "primary"),
    settings: run("speed", "立即优选"),
  };
  const enabled = (items) => items.filter((x) => x.enable).length;
  const alerts = sourceRows().filter(hasAlert).length;
  const summary = {
    trackers: `共 ${cfg.trackers.length} 个域名，已启用 ${enabled(cfg.trackers)} 个`,
    sources:
      `已启用 ${enabled(cfg.hosts_sources)} 个订阅源` +
      (alerts ? `，${alerts} 个需要检查` : `，缓存有效期 ${cfg.subscriptions.cache_days} 天`),
    clients: `已启用 ${enabled(cfg.torrent_clients)} 个下载器`,
    hosts: `${status.hosts.preview ? "预览文件 · preview.hosts" : "Hosts 管理区"}　${status.hosts.backups.length} 份备份`,
    logs: "最近 500 行运行记录",
    settings: "管理独立计划和 Cloudflare 测速参数",
  };
  $("#titlebar").innerHTML = actions[page]
    ? `<p>${esc(summary[page])}</p><div class="actions">${actions[page]}</div>`
    : "";
  $("#titlebar").hidden = !actions[page];
  const alertsList = [];
  if (page !== "overview" && status.hosts.paused)
    alertsList.push(`已暂停写入，定时任务仍可更新数据。${button("恢复写入", "resume", "play", "mini")}`);
  if (page !== "overview" && !status.hosts.exists) alertsList.push("未找到 Hosts 文件，请检查挂载路径。");
  if (cfg.auth.initial && page !== "account")
    alertsList.push('正在使用初始密码。<a href="#account">修改密码' + icon("next") + "</a>");
  $("#alerts").innerHTML = alertsList
    .map((text) => `<div class="notice"> ${icon("info")}<div>${text}</div></div>`)
    .join("");
  progress();
}

export function progress() {
  const { active, pending } = state.run.scheduler;
  const detail = active
    ? `${kinds[active.kind]} · ${active.message}`
    : pending.length
      ? "已进入任务队列"
      : "";
  if (state.page === "overview") updateActivity();
  for (const btn of document.querySelectorAll('button[data-action="run"]')) {
    const busy = active?.kind === btn.dataset.id || pending.includes(btn.dataset.id);
    btn.disabled = busy || btn.hasAttribute("aria-busy");
    btn.classList.toggle("running", busy);
  }
  const region = $("#progress");
  const message = detail + (pending.length ? ` · 排队 ${pending.length} 项` : "");
  const hidden = state.page === "overview";
  if (region.textContent !== message || !!$(".sr-only", region) !== hidden) {
    region.innerHTML = detail
      ? `<div class="${hidden ? "sr-only" : "notice live"}"><span class="spinner"></span>${esc(message)}</div>`
      : "";
  }
}

function searchBox(id, description, value) {
  return `<div class="search">${icon("search")}<input id="${id}" type="search" autocomplete="off" placeholder="${description}" aria-label="${description}" value="${esc(value)}"></div>`;
}

const trackerStatus = {
  manual: ["白名单", "good"],
  cloudflare: ["Cloudflare", "good"],
  unknown: ["待复检", "warn"],
  other: ["非 Cloudflare", "neutral"],
};
function trackerRows() {
  const { cfg, run: s, search, filter } = state;
  const query = search.trim().toLowerCase();
  const list = cfg.trackers.filter((t) => {
    if (![t.domain, t.name, ...(s.current[t.domain] || [])].join(" ").toLowerCase().includes(query))
      return false;
    if (filter === "attention")
      return t.enable && !["cloudflare", "manual"].includes(s.checks[t.domain]?.state);
    return filter === "all" || t.enable === (filter === "on");
  });
  if (!list.length) return empty("search", "没有匹配的 Tracker", "试试其他关键词或筛选条件。");
  return table(
    ["Tracker 域名", "Cloudflare 检测", "优选 IP", "启用", "操作"],
    list.map((t) => {
      const stateTag = trackerStatus[s.checks[t.domain]?.state] || ["待检查"];
      const ips = t.enable ? s.current[t.domain] || [] : [];
      const ipText = ips
        .map(
          (ip) =>
            `<div class="address"><span class="mono">${addressText(ip)}</span>${control("复制地址", "copy-ip", "copy", ip)}</div>`,
        )
        .join("");
      return `<tr><td class="tracker-name"><div><b>${esc(t.domain)}</b>${t.name !== t.domain ? `<small>${esc(t.name)}</small>` : ""}</div></td>
    <td>${t.enable ? pill(...stateTag) : pill("已停用")}</td>
    <td class="tracker-ip">${ipText || "—"}</td>
    <td>${toggle("tracker-toggle", t.domain, t.enable, t.domain)}</td>
    <td>${control("移除域名", "tracker-remove", "trash", t.domain, "danger")}</td></tr>`;
    }),
    "tracker-table",
  );
}

function trackers() {
  if (!state.cfg.trackers.length)
    return `<div class="panel">${empty("links", "添加第一个 Tracker", "支持直接粘贴 Tracker 地址，或从已启用的下载器批量导入。", button("添加 Tracker", "tracker-add", "plus", "primary"))}</div>`;
  return `<div class="panel list">
  <div class="toolbar">
   ${searchBox("search", "搜索域名、名称或 IP", state.search)}
   <select id="filter" aria-label="筛选 Tracker">${Object.entries({
     all: "全部状态",
     on: "已启用",
     off: "已停用",
     attention: "待确认",
   })
     .map(([v, label]) => `<option value="${v}" ${state.filter === v ? "selected" : ""}>${label}</option>`)
     .join("")}</select>
   <span class="grow"></span>${run("update", "重新检测", "mini")}
   ${button("清空列表", "tracker-clear", "trash", "mini danger")}
  </div>
  <div id="tracker-list">${trackerRows()}</div></div>
  <p class="tip">首次使用请在<a href="#overview">概览</a>中运行 IP 优选。删除的域名会在导入时跳过，手动添加即可恢复。</p>`;
}

export const profiles = { github: "GitHub", tmdb: "TMDB", both: "GitHub + TMDB", custom: "自定义" };
function subscriptionList() {
  const query = state.sourceQuery.toLowerCase().trim();
  const rows = sourceRows().filter((row) => {
    const item = row.item;
    if (state.sourceFilter === "attention" && !hasAlert(row)) return false;
    if (state.sourceFilter === "disabled" && item.enable) return false;
    return [item.name, item.url, profiles[item.profile], ...item.mirrors]
      .join(" ")
      .toLowerCase()
      .includes(query);
  });
  if (!rows.length)
    return empty(
      "search",
      !query && state.sourceFilter === "attention" ? "目前没有异常订阅" : "没有匹配的订阅",
      "切换到全部订阅或使用其他关键词。",
    );
  return table(
    ["订阅源", "当前状态", "可用 / 解析", "上次成功", "启用", "操作"],
    rows.map(({ item, result: r }) => {
      const message = item.enable
        ? r.error || (r.last_success ? (r.endpoint > 0 ? `备用地址 ${r.endpoint}` : "主地址") : "尚未更新")
        : "";
      const progress =
        r.last_success && item.enable && r.total
          ? `<span class="ratio"><b>${esc(r.count)}</b> / ${esc(r.total)}</span><progress max="${esc(r.total)}" value="${esc(r.count)}" aria-label="可用域名占比"></progress>`
          : "—";
      return `<tr><td class="source-name"><div class="source-label">${sourceIcon(item.profile)}<div>
      <b>${esc(item.name)}</b><small title="${esc(item.url)}">${esc(item.url)}</small></div></div></td>
     <td class="source-state">${health(r.status)}${message ? `<small>${esc(message)}</small>` : ""}</td>
     <td class="source-ratio">${progress}</td>
     <td class="source-time">${stamp(r.last_success)}</td>
     <td>${toggle("source-toggle", item.id, item.enable, item.name)}</td>
     <td><div class="actions">${button("测试", "source-test", "heart", "mini", item.id)}
       ${control("编辑订阅", "source-edit", "edit", item.id)}
       ${control("删除订阅", "source-remove", "trash", item.id, "danger")}</div></td></tr>`;
    }),
    "source-table",
  );
}

export function filterRows() {
  if ($("#tracker-list")) $("#tracker-list").innerHTML = trackerRows();
  if ($("#source-list")) {
    for (const b of document.querySelectorAll(".filters button"))
      b.setAttribute("aria-pressed", String(b.dataset.id === state.sourceFilter));
    $("#source-list").innerHTML = subscriptionList();
  }
}

function sources() {
  const items = sourceRows();
  if (!items.length)
    return `<div class="panel">${empty("rss", "还没有订阅", "可以从预设选择，也可以填写自己的订阅地址和备用地址。", button("添加订阅", "source-edit", "plus", "primary"))}</div>`;
  const filters = [
    ["all", "全部", items.length],
    ["attention", "需关注", items.filter(hasAlert).length],
    ["disabled", "已停用", items.filter((x) => !x.item.enable).length],
  ]
    .map(
      ([value, label, count]) =>
        `<button type="button" data-action="source-filter" data-id="${value}" aria-pressed="${state.sourceFilter === value}">${label}<span>${count}</span></button>`,
    )
    .join("");
  return `<div class="panel list">
   <div class="toolbar subscription-tools">
    <div role="group" aria-label="筛选订阅状态" class="filters">${filters}</div>
    ${searchBox("source-search", "搜索名称或订阅地址", state.sourceQuery)}
   </div>
   <div id="source-list">${subscriptionList()}</div></div>
   <p class="tip">优先采用 HTTPS 验证通过且延迟较低的地址。可用域名包含有效期内的缓存。单独测试订阅不会修改 Hosts。</p>`;
}

function clients() {
  const items = state.cfg.torrent_clients;
  if (!items.length)
    return `<div class="panel">${empty("drive", "连接下载器", "可从 qBittorrent 或 Transmission 批量导入 Tracker。", button("添加下载器", "client-edit", "plus", "primary"))}</div>`;
  return `<div class="client-grid">${items
    .map((c) => {
      const qb = c.type === "qbittorrent";
      const clientHost = c.host.includes(":") ? "[" + c.host + "]" : c.host;
      return `<article class="panel client">
   <div class="client-head">
    <span class="symbol ${qb ? "blue" : "amber"}">${icon(qb ? "drive" : "down")}</span>
    <div><h2>${esc(c.name)}</h2>
    <small>${qb ? "qBittorrent" : "Transmission"} · ${qb ? (c.has_api_key ? "API Key" : "WebUI") : "RPC"}</small></div>
    ${toggle("client-toggle", c.id, c.enable, c.name)}</div>
   <code>${c.use_https ? "https" : "http"}://${esc(clientHost)}:${esc(c.port)}${qb ? "" : esc(c.path)}</code>
   <div class="actions">${button("测试连接", "client-test", "heart", "mini", c.id)}
    <span class="grow"></span>${control("编辑下载器", "client-edit", "edit", c.id)}
    ${control("删除下载器", "client-remove", "trash", c.id, "danger")}</div></article>`;
    })
    .join("")}</div>
 <p class="tip">只从已启用的下载器导入。可在<a href="#settings">定时与测速</a>开启自动导入。</p>`;
}

let currentFile = "";
export function filterContents() {
  const el = $("#contents");
  if (!el) return;
  const isLog = state.page === "logs";
  const query = (isLog ? state.logQuery : state.hostQuery).trim().toLowerCase();
  const lines = currentFile.split("\n");
  if (!lines.at(-1)) lines.pop();
  const display = [];
  for (const [n, line] of lines.entries()) {
    if (query && !line.toLowerCase().includes(query)) continue;
    let value = esc(line);
    if (isLog) {
      value = value.replace(/\b(INFO|WARNING|ERROR|CRITICAL|DEBUG)\b/, (m) => `<b class="log-${m}">${m}</b>`);
    } else if (line.trimStart().startsWith("#")) {
      value = `<span class="comment">${value}</span>`;
    } else {
      value = value.replace(/^(\s*)([a-f\d:.]+)(?=\s)/i, "$1<b>$2</b>");
    }
    display.push(`<span class="code-line" data-line="${n + 1}">${value}</span>`);
  }
  el.innerHTML = display.join("\n");
  $("#file-empty").hidden = display.length !== 0;
  $("#file-empty").textContent = query ? "没有匹配的记录" : "暂无内容";
  $("#file-count").textContent = query ? `匹配 ${display.length} 行` : `共 ${lines.length} 行`;
  const copy = $('[data-action="copy"]');
  copy.innerHTML = icon("copy") + (query ? "复制匹配行" : isLog ? "复制日志" : "复制");
  copy.disabled = !display.length;
  if (isLog && !query) el.scrollTop = el.scrollHeight;
  else el.scrollTop = 0;
}
export function copyContents() {
  if (!currentFile) return "";
  if (!$("#file-search")?.value.trim()) return currentFile;
  return $("#contents").textContent;
}
function viewer(log = false) {
  currentFile = "";
  const { cfg, run: s } = state;
  const codeView = `<div class="code-panel">
  <div class="viewer-bar"><div class="document-title">${icon(log ? "terminal" : "file")}
    <b>${log ? "运行记录" : s.hosts.preview ? "preview.hosts" : "当前 Hosts"}</b>
    <span id="file-count"></span></div>
    ${searchBox("file-search", log ? "筛选日志" : "搜索 IP 或域名", log ? state.logQuery : state.hostQuery)}
    ${log ? "" : button("复制", "copy", "copy", "mini")}
  </div>
  <pre id="contents" tabindex="0" aria-label="${log ? "日志" : "Hosts 文件内容"}">读取中…</pre>
  <p id="file-empty" hidden></p></div>`;
  if (log) return codeView;
  const copy = s.hosts.preview
    ? "仅写入配置目录中的 preview.hosts。"
    : "仅修改 PT-Accelerator 标记范围，保留其他记录。";
  return (
    codeView +
    `<div class="toolbar bottom"><div><b>已配置 ${cfg.custom_hosts.length} 条固定记录</b><small>${copy}固定记录优先于 Tracker 和订阅。</small></div>
    ${s.hosts.paused ? button("恢复写入", "resume", "play", "primary") : button("移除管理区并暂停", "pause", "pause", "danger")}</div>`
  );
}

const schedules = {
  "0 0 * * *": "每天 00:00",
  "30 3 * * *": "每天 03:30",
  "0 6 * * *": "每天 06:00",
  "15 */6 * * *": "每 6 小时的第 15 分钟",
  "0 */12 * * *": "每天 00:00 和 12:00",
};
export const scheduleLabel = (cron) =>
  Object.hasOwn(schedules, cron.trim()) ? schedules[cron.trim()] : "自定义 Cron";

function settings() {
  const { cfg, run: s } = state;
  const cf = cfg.cloudflare;
  return (
    `<form id="settings-form" class="form-layout">` +
    panel(
      "独立任务计划",
      `<div class="fields"><p class="description">${esc(s.scheduler.timezone)} 时区。关闭的任务仍可手动运行。</p>
      ${Object.entries({
        cloudflare: "Cloudflare 优选",
        subscriptions: "更新 Hosts 订阅",
        auto_import: "从下载器导入 Tracker",
      })
        .map(
          ([k, title]) =>
            `<div class="plan"><div>${check(k, title, cfg[k].enable)}<small>${scheduleLabel(cfg[k].cron)}</small></div>
            <input list="cron-options" name="${k}_cron" autocomplete="off" aria-label="${title} Cron" value="${esc(cfg[k].cron)}" required></div>`,
        )
        .join("")}
       <datalist id="cron-options">${Object.entries(schedules)
         .map(([cron, label]) => `<option value="${cron}">${label}</option>`)
         .join("")}</datalist>
       <small>Cron 依次填写分、时、日、月、星期。星期一为 0，星期日为 6。</small>
       ${field("订阅缓存有效期（天）", "cache_days", cfg.subscriptions.cache_days, { type: "number", attrs: 'min="1" max="30"' })}</div>`,
      "",
      "",
      "clock",
    ) +
    panel(
      "测速选项",
      `<div class="fields">
        <div class="choices">${check("ipv4", "IPv4", cf.ipv4)}${check("ipv6", "IPv6", cf.ipv6)}${check("download", "下载测速", cf.download)}</div>
        ${field("CFST 额外参数", "additional_args", cf.additional_args, {
          optional: true,
          placeholder: "例如 -n 60 -tl 200 -tlr 0.2",
          hint: "默认只测延迟。设置 -dn、-dt 或 -sl 会启用下载测速，-dd 可强制关闭。IPv4 和 IPv6 分别运行。",
        })}
        <label>已保存的参数<code>${esc(s.cfst.args.join(" ") || "参数需要调整")}</code></label>
        <details><summary>支持的参数与网段设置</summary>
        <p>可用参数有 -n、-t、-dn、-dt、-tp、-tl、-tll、-tlr、-sl、-p、-dd、-httping、-httping-code、-cfcolo。</p>
        <p>自定义 Cloudflare 网段可放进配置目录的 cfst/ip.txt 或 cfst/ipv6.txt，每行一个 CIDR。</p></details></div>`,
      "",
      "",
      "speed",
    ) +
    '<div class="actions"><button type="submit" class="primary">保存设置</button></div></form>'
  );
}

function account() {
  return panel(
    "修改管理员账户",
    `<form class="fields" id="account-form"><p class="description">更新密码后，其他设备需要重新登录。</p>
      ${field("用户名", "username", state.cfg.auth.username, { attrs: 'autocomplete="username"' })}
      ${field("当前密码", "current_password", "", { type: "password", attrs: 'autocomplete="current-password"' })}
      ${field("新密码", "new_password", "", { type: "password", attrs: 'minlength="8" autocomplete="new-password"', hint: "至少 8 个字符，最多 72 个 UTF-8 字节。" })}
      ${field("确认新密码", "confirm_password", "", { type: "password", attrs: 'minlength="8" autocomplete="new-password"' })}
      <div><button class="primary" type="submit">更新账户</button></div></form>`,
    "",
    "account",
    "lock",
  );
}

export async function render() {
  header();
  const p = state.page;
  const views = {
    overview,
    trackers,
    sources,
    clients,
    hosts: () => viewer(false),
    settings,
    account,
    logs: () => viewer(true),
  };
  $("#view").innerHTML = views[p]();
  $("#view").setAttribute("aria-busy", "false");
  progress();
  if (["hosts", "logs"].includes(p)) {
    const el = $("#contents");
    try {
      const data = await api(p === "hosts" ? "current-hosts" : "logs?lines=500");
      if (el !== $("#contents")) return;
      currentFile = data[p] || "";
      filterContents();
    } catch (err) {
      el.textContent = err.message;
    }
  }
}
