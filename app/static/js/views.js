import {
  $,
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
  when,
} from "./ui.js";

const run = (kind, label = kinds[kind], emphasis = "") =>
  button(label, "run", kind === "speed" ? "speed" : kind === "import" ? "down" : "refresh", emphasis, kind);
export function shell() {
  $("#nav").innerHTML = Object.entries(pages)
    .map(
      ([id, [label, symbol]], i) =>
        (i === 0 ? "<p>工作台</p>" : i === 4 ? "<p>系统</p>" : "") +
        `<a href="#${id}">${icon(symbol)}${label}</a>`,
    )
    .join("");
  $("#refresh").innerHTML = icon("refresh");
  $("#logout").innerHTML = icon("logout");
}

export function header() {
  const { cfg, run: status, page } = state;
  const title = pages[page][0];
  document.title = title + " · PT-Accelerator";
  $("#crumb").textContent = title;
  $("#identity").innerHTML = icon("user") + esc(cfg.auth.username);
  $("#version").textContent = "PT-Accelerator  /  v" + cfg.version;
  $("#service-state").innerHTML =
    `<i class="dot ${status.scheduler.running ? "" : "off"}"></i>${status.scheduler.running ? "调度器运行中" : "调度器已暂停"}`;
  for (const node of $("#nav").querySelectorAll("a")) {
    if (node.hash === "#" + page) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  }
  const actions = {
    overview: run("sources", "仅更新订阅") + run("all", "全部更新", "primary"),
    trackers:
      button("白名单", "whitelist", "shield") +
      run("import") +
      button("添加 Tracker", "tracker-add", "plus", "primary"),
    sources: run("sources") + button("添加订阅", "source-edit", "plus", "primary"),
    clients: run("import") + button("添加下载器", "client-edit", "plus", "primary"),
    hosts: button("恢复备份", "recover", "clock") + button("固定记录", "custom", "edit", "primary"),
    logs: button("复制日志", "copy", "copy") + button("刷新日志", "refresh", "refresh", "primary"),
    settings: run("speed", "立即优选"),
  };
  $("#titlebar").innerHTML = `<h1>${title}</h1><div class="actions">${actions[page] || ""}</div>`;
  const banners = [];
  if (status.hosts.paused)
    banners.push(`写入已暂停。定时任务仍可更新数据。${button("恢复写入", "resume", "", "mini")}`);
  if (!status.hosts.exists) banners.push("未找到 Hosts 文件，请检查挂载路径。");
  else if (status.hosts.preview) banners.push("预览模式 · 仅写入配置目录的 preview.hosts。");
  if (cfg.auth.initial && page !== "account")
    banners.push('正在使用初始密码，建议<a href="#account">修改密码</a>。');
  $("#alerts").innerHTML = banners
    .map((text) => `<div class="notice">${icon("info")}<div>${text}</div></div>`)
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
  $("#progress").innerHTML = detail
    ? `<div class="notice live"><span class="spinner"></span>${esc(detail)}
      ${pending.length ? `<span class="end">等待 ${pending.length} 项</span>` : ""}</div>`
    : "";
}

const panel = (
  title,
  content,
  right = "",
  classes = "",
) => `<section class="panel ${classes}"><div class="panel-head">
   <h2>${title}</h2>${right}</div>${content}</section>`;
const empty = (
  symbol,
  heading,
  hint,
  action = "",
) => `<div class="empty"><div class="empty-icon">${icon(symbol)}</div>
  <h3>${heading}</h3><p>${hint}</p>${action}</div>`;
const stats = (sym, label, value, total, hint, page, tone) =>
  `<a class="stat panel ${tone}" href="#${page}"><div class="stat-label"><b>${icon(sym)}</b>${label}${icon("arrow")}</div>
     <div class="number">${value}<span> / ${total}</span></div><p>${hint}</p></a>`;
const table = (
  heads,
  rows,
) => `<div class="table-wrap"><table><thead><tr>${heads.map((h) => `<th>${h}</th>`).join("")}</tr></thead>
  <tbody>${rows.join("")}</tbody></table></div>`;
const resultPill = (label) =>
  ({ success: pill("成功", "good"), partial: pill("部分完成", "warn"), failed: pill("未完成", "bad") })[
    label
  ] || pill("待运行");

function overview() {
  const { cfg, run: s } = state;
  const active = cfg.trackers.filter((t) => t.enable).length;
  const enabled = cfg.hosts_sources.filter((o) => o.enable).length;
  const healthy = Object.values(s.sources).filter((o) => o.status === "healthy").length;
  const cached = Object.values(s.sources).filter((o) => o.status === "cached").length;
  const partial = Object.values(s.sources).filter((o) => o.status === "partial").length;
  const installed = s.applied;
  const count = cfg.torrent_clients.filter((c) => c.enable).length;
  const statsRow = `<div class="stats">
    ${stats("links", "启用的 Tracker", active, cfg.trackers.length, active ? "管理站点域名和优选 IP" : "从下载器导入或手动添加", "trackers", "teal")}
    ${stats("globe", "正常订阅", healthy, enabled, partial ? `${partial} 个源部分可用` : cached ? `${cached} 个源正在使用缓存` : enabled ? "统计已启用的订阅" : "还未启用订阅", "sources", "blue")}
    ${stats("drive", "启用的下载器", count, cfg.torrent_clients.length, count ? "连接和导入设置" : "支持 qBittorrent 和 Transmission", "clients", "amber")}</div>`;
  const list = ["4", "6"]
    .map((fam) => {
      const result = s.speed[fam];
      const on = cfg.cloudflare["ipv" + fam];
      return `<div class="metric"><div class="row-title"><span>IPv${fam}</span>${on ? (result ? pill("已优选", "good") : pill("待优选")) : pill("未启用")}</div>
      <strong>${on ? esc(result?.ip || "—") : "—"}</strong>
      <small>${result && on ? `${esc(result.ms)} ms · ${when(result.time)}` : on ? "等待本机测速" : "可在定时与测速中开启"}</small></div>`;
    })
    .join("");
  const speed = panel(
    "Cloudflare IP 优选",
    `<div class="metrics">${list}</div>
      ${s.cfst.available ? "" : '<p class="warning-data">未找到 CFST 程序，订阅更新可独立运行。</p>'}`,
    run("speed", "立即优选", "mini"),
    "speed-panel",
  );
  const applied = s.hosts.paused ? "已暂停" : installed ? `${installed.count} 条` : "尚未写入";
  const last = panel(
    "Hosts 管理区",
    `<div class="hosts-summary"><strong>${applied}</strong>
    <p>上次写入检查<span>${when(installed?.time)}</span></p>
    <p>可用备份<span>${s.hosts.backups.length} 份</span></p></div>`,
    '<a href="#hosts">查看文件 →</a>',
  );
  const history = Object.values(s.scheduler.history).sort((a, b) => b.finished - a.finished);
  const recent = panel(
    "最近任务",
    history.length
      ? `<div class="history">${history
          .map(
            (h) =>
              `<div><div class="meta-row">${resultPill(h.status)}<b>${esc(kinds[h.kind])}</b><time>${when(h.finished)}</time></div><p>${esc(h.message)}</p></div>`,
          )
          .join("")}</div>`
      : empty("heart", "还没有任务记录", "运行一次更新，即可查看每项任务的结果。"),
    '<a href="#logs">查看日志 →</a>',
  );
  const schedule = panel(
    "定时任务",
    `<div class="schedule">${["speed", "sources", "import"]
      .map(
        (k) =>
          `<div><span class="symbol">${icon(k === "speed" ? "speed" : k === "sources" ? "globe" : "down")}</span>
        <div><b>${kinds[k]}</b><small>${s.scheduler.next[k] ? "下次 " + when(s.scheduler.next[k]) : "未开启"}</small></div>
        ${control("立即" + kinds[k], "run", "play", k)}</div>`,
      )
      .join("")}</div>`,
    '<a href="#settings">设置 →</a>',
  );
  return statsRow + `<div class="board">${speed}${last}${recent}${schedule}</div>`;
}

function trackerRows() {
  const { cfg, run: s, search, filter } = state;
  const list = cfg.trackers.filter(
    (t) =>
      (" " + t.domain + " " + t.name).toLowerCase().includes(search.toLowerCase()) &&
      (filter === "all" || t.enable === (filter === "on")),
  );
  const tags = {
    manual: pill("白名单", "good"),
    cloudflare: pill("Cloudflare", "good"),
    unknown: pill("待复检", "warn"),
    other: pill("非 Cloudflare", "neutral"),
  };
  return list.length
    ? table(
        ["Tracker 域名", "检测结果", "优选 IP", "启用", ""],
        list.map((t) => {
          const ips = s.current[t.domain] || [];
          return `<tr><td><b>${esc(t.domain)}</b>${t.name !== t.domain ? `<small>${esc(t.name)}</small>` : ""}</td>
    <td>${t.enable ? tags[s.checks[t.domain]?.state] || pill("待检查") : pill("已停用")}</td>
    <td class="mono">${t.enable && ips.length ? ips.map(esc).join("<br>") : "—"}</td>
    <td>${toggle("tracker-toggle", t.domain, t.enable, t.domain)}</td>
    <td>${control("删除", "tracker-remove", "trash", t.domain, "danger")}</td></tr>`;
        }),
      )
    : empty("search", "没有匹配的 Tracker", "换个域名或筛选条件试试。");
}
export function filterRows() {
  $("#tracker-list").innerHTML = trackerRows();
}
function trackers() {
  if (!state.cfg.trackers.length)
    return `<div class="panel">${empty(
      "links",
      "添加第一个 Tracker",
      "粘贴域名或 Tracker 地址，也可以从已启用的下载器导入。",
      button("添加 Tracker", "tracker-add", "plus", "primary"),
    )}</div>`;
  return `<div class="panel"><div class="toolbar"><div class="search">${icon("search")}
    <input id="search" aria-label="搜索 Tracker" placeholder="搜索域名或名称" value="${esc(state.search)}"></div>
    <select id="filter" aria-label="筛选 Tracker">${Object.entries({
      all: "全部状态",
      on: "已启用",
      off: "已停用",
    })
      .map(([k, v]) => `<option value="${k}" ${state.filter === k ? "selected" : ""}>${v}</option>`)
      .join("")}</select>
    <span class="grow"></span>${run("update", "重新检测", "mini")}${button("清空列表", "tracker-clear", "", "mini danger")}</div>
    <div id="tracker-list">${trackerRows()}</div></div>
    <p class="tip">首次使用请在概览中运行一次 IP 优选。删除的域名不会随定时导入重新出现，可通过手动添加恢复。</p>`;
}

const health = (key) =>
  ({
    healthy: pill("正常", "good"),
    pending: pill("待检查"),
    disabled: pill("已停用"),
    partial: pill("部分可用", "warn"),
    cached: pill("使用缓存", "warn"),
    expired: pill("已过期", "bad"),
    failed: pill("不可用", "bad"),
  })[key] || pill("待检查");
export const profiles = { github: "GitHub", tmdb: "TMDB", both: "GitHub + TMDB", custom: "自定义" };
function sources() {
  const { cfg, run: s } = state;
  if (!cfg.hosts_sources.length)
    return `<div class="panel">${empty("globe", "还没有订阅", "可以为同一个源设置多个备用地址。", button("添加订阅", "source-edit", "plus", "primary"))}</div>`;
  const rows = cfg.hosts_sources.map((item) => {
    const v = s.sources[item.id] || {};
    const endpoint = v.endpoint > 0 ? `备用 ${v.endpoint}` : "主地址";
    return `<tr>
      <td class="source-label"><b>${esc(item.name)}</b><small title="${esc(item.url)}">${esc(item.url)}</small></td>
      <td>${health(v.status)}<small>${!item.enable ? "" : esc(v.error || (v.last_success ? endpoint : ""))}</small></td>
      <td>${v.last_success && item.enable ? `${v.count} / ${v.total}` : "—"}</td>
      <td>${when(v.last_success)}</td>
      <td>${toggle("source-toggle", item.id, item.enable, item.name)}</td>
      <td><div class="actions">${button("测试", "source-test", "", "mini", item.id)}${control("编辑", "source-edit", "edit", item.id)}
      ${control("删除", "source-remove", "trash", item.id, "danger")}</div></td></tr>`;
  });
  return `<div class="panel">${table(["订阅源", "状态", "验证 / 解析", "上次成功", "启用", "操作"], rows)}</div>
    <p class="tip">优先采用 HTTPS 验证通过且延迟较低的 IP。部分可用时，仅保留验证通过的记录或 ${esc(cfg.subscriptions.cache_days)} 天内的缓存。测试不会写入 Hosts。</p>`;
}
function clients() {
  const items = state.cfg.torrent_clients;
  if (!items.length)
    return `<div class="panel">${empty(
      "drive",
      "还没有下载器",
      "连接 qBittorrent 或 Transmission 后即可导入 Tracker。",
      button("添加下载器", "client-edit", "plus", "primary"),
    )}</div>`;
  return `<div class="client-grid">${items
    .map(
      (c) => `<article class="panel">
    <div class="client-head"><span class="symbol">${icon("drive")}</span><div><h2>${esc(c.name)}</h2>
    <small>${c.type === "qbittorrent" ? "qBittorrent" : "Transmission"} · ${c.has_api_key ? "API Key" : "WebUI"}</small></div>
    ${toggle("client-toggle", c.id, c.enable, c.name)}</div>
    <code>${c.use_https ? "https" : "http"}://${esc(c.host)}:${esc(c.port)}${c.type === "transmission" ? esc(c.path) : ""}</code>
    <div class="actions">${button("测试连接", "client-test", "heart", "mini", c.id)}<span class="grow"></span>
    ${control("编辑", "client-edit", "edit", c.id)}${control("删除", "client-remove", "trash", c.id, "danger")}</div></article>`,
    )
    .join("")}</div>
    <p class="tip">只有启用的下载器会参与导入。定时导入可在<a href="#settings">定时与测速</a>中设置。</p>`;
}

function hosts() {
  const { cfg, run: s } = state;
  return (
    `<div class="notice">${icon("shield")}<div>仅修改 PT-Accelerator 标记范围。保留系统记录，固定记录优先于 Tracker 和订阅。</div></div>` +
    panel(
      "当前 Hosts",
      '<pre id="contents" tabindex="0">读取中…</pre>',
      `<div class="actions">${button("复制", "copy", "copy", "mini")}${button("刷新", "refresh", "refresh", "mini")}</div>`,
    ) +
    `<div class="toolbar bottom"><small>已配置 ${cfg.custom_hosts.length} 条固定记录</small><span class="grow"></span>
       ${s.hosts.paused ? button("恢复写入", "resume", "play", "primary") : button("移除管理区并暂停", "pause", "pause", "danger")}</div>`
  );
}

function settings() {
  const { cfg, run: s } = state;
  const cf = cfg.cloudflare;
  return (
    `<form id="settings-form" class="form-layout">` +
    panel(
      "独立任务计划",
      `<div class="fields"><p class="description">时区 ${esc(s.scheduler.timezone)}。关闭定时任务后仍可手动运行。Cron 依次填写分、时、日、月、星期。星期一为 0，星期日为 6。</p>
      ${Object.entries({
        cloudflare: "Cloudflare 优选",
        subscriptions: "更新 Hosts 订阅",
        auto_import: "从下载器导入 Tracker",
      })
        .map(
          ([k, title]) =>
            `<div class="plan">${check(k, title, cfg[k].enable)}<input name="${k}_cron" aria-label="${title} Cron" value="${esc(cfg[k].cron)}" required></div>`,
        )
        .join("")}
       ${field("订阅缓存有效期（天）", "cache_days", cfg.subscriptions.cache_days, { type: "number", attrs: 'min="1" max="30"' })}</div>`,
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
    ) +
    '<div class="actions"><button type="submit" class="primary">保存设置</button></div></form>'
  );
}

function account() {
  return panel(
    "修改管理员账户",
    `<form class="fields" id="account-form">
      ${field("用户名", "username", state.cfg.auth.username, { attrs: 'autocomplete="username"' })}
      ${field("当前密码", "current_password", "", { type: "password", attrs: 'autocomplete="current-password"' })}
      ${field("新密码", "new_password", "", { type: "password", attrs: 'minlength="8" autocomplete="new-password"', hint: "至少 8 个字符，最多 72 个 UTF-8 字节。" })}
      ${field("确认新密码", "confirm_password", "", { type: "password", attrs: 'minlength="8" autocomplete="new-password"' })}
      <div><button class="primary" type="submit">更新账户</button></div></form>`,
    "",
    "account",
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
    hosts,
    settings,
    account,
    logs: () => panel("运行记录", '<pre id="contents" tabindex="0">读取中…</pre>', "最近 500 行"),
  };
  $("#view").innerHTML = views[p]();
  if (["hosts", "logs"].includes(p)) {
    const el = $("#contents");
    try {
      const data = await api(p === "hosts" ? "current-hosts" : "logs?lines=500");
      el.textContent = data[p] || "暂无内容";
      if (p === "logs") el.scrollTop = el.scrollHeight;
    } catch (err) {
      el.textContent = err.message;
    }
  }
}
