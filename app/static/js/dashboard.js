import {
  $,
  addressText,
  button,
  control,
  empty,
  esc,
  hasAlert,
  health,
  icon,
  jump,
  kinds,
  panel,
  pill,
  run,
  sourceIcon,
  sourceRows,
  stamp,
  state,
} from "./ui.js";

const latest = () => Object.values(state.run.scheduler.history).sort((a, b) => b.finished - a.finished);
const nextTasks = () =>
  ["speed", "sources", "import"]
    .map((kind) => ({ kind, at: state.run.scheduler.next[kind] }))
    .sort((a, b) => (a.at || Infinity) - (b.at || Infinity));

function activity() {
  const s = state.run;
  const { active, pending } = s.scheduler;
  const job = latest()[0];
  const waiting = pending.length ? ` · 排队 ${pending.length} 项` : "";
  if (active || pending.length)
    return {
      tone: "busy",
      badge: "任务执行中" + waiting,
      title: kinds[active?.kind || pending[0]] || "正在更新",
      text: esc(active?.message || "正在准备任务…"),
    };
  if (!s.hosts.exists)
    return {
      tone: "bad",
      badge: "需要处理",
      title: "未找到 Hosts 文件",
      text: "请检查容器中的文件路径和挂载设置。",
    };
  if (s.hosts.paused)
    return {
      tone: "warn",
      badge: "自动写入已暂停",
      title: "Hosts 已暂停写入",
      text: "定时任务仍可运行。恢复后将按当前设置重新生成管理区。",
    };
  const subs = sourceRows().filter((x) => x.item.enable);
  const issues = subs.filter(hasAlert).length;
  const next = nextTasks()[0];
  const nextLabel = !s.scheduler.running
    ? "定时调度已暂停"
    : next.at
      ? `下次${kinds[next.kind]}　${stamp(next.at)}`
      : "所有定时任务均已关闭";
  if (!job)
    return {
      badge: "首次使用",
      title: "准备就绪",
      tone: "good",
      text: subs.length
        ? `已启用 ${subs.length} 个订阅源，可先更新订阅，或同时优选 IP。`
        : "添加订阅源或 Tracker 后，运行首次更新。",
    };
  const problem = job.status !== "success";
  const titles = {
    all: issues ? "更新完成，需检查订阅" : "全部更新成功",
    sources: issues ? "订阅需要检查" : "订阅更新成功",
    speed: "IP 优选完成",
    import: "Tracker 导入完成",
    update: "Tracker 检查完成",
    apply: "配置已应用",
    resume: "已恢复自动写入",
  };
  const title =
    job.status === "failed"
      ? `${kinds[job.kind]}未完成`
      : job.status === "partial"
        ? `${kinds[job.kind]}部分完成`
        : titles[job.kind] || "任务已完成";
  return {
    badge: `最近任务　${stamp(job.finished)}`,
    title,
    tone: job.status === "failed" ? "bad" : problem || issues ? "warn" : "good",
    text: issues
      ? `<a href="#sources" data-attention>${issues} 个订阅源需要检查 ${icon("next")}</a>` +
        (problem ? ' <a href="#logs">查看日志</a>' : "")
      : problem
        ? '任务详情已记录。<a href="#logs">查看日志 ' + icon("next") + "</a>"
        : nextLabel,
  };
}

function activityMarkup() {
  const { tone, title, text, badge } = activity();
  return `<div class="hero-caption ${tone}">${tone === "busy" ? '<span class="spinner"></span>' : icon(tone === "good" ? "tick" : "alert")}<span>${badge}</span></div>
   <h2>${esc(title)}</h2><p>${text}</p>`;
}

let rendered = "";
export function updateActivity() {
  const el = $("#activity");
  if (!el) return;
  const drawing = activityMarkup();
  if (!el.childElementCount || rendered !== drawing) {
    el.innerHTML = drawing;
    rendered = drawing;
  }
}

function summary() {
  const { cfg, run: s } = state;
  const trackers = cfg.trackers,
    clients = cfg.torrent_clients;
  const enabled = (rows) => rows.filter((x) => x.enable).length;
  const sources = sourceRows().filter((x) => x.item.enable);
  const good = sources.filter((x) => x.result.status === "healthy").length;
  const issues = sources.filter(hasAlert).length;
  const pending = sources.filter((x) => x.result.status === "pending").length;
  function metric(page, symbol, color, label, value, total, detail) {
    const count = total ? `<span class="denominator"> / ${total}</span>` : "";
    return `<a class="metric ${color}" href="#${page}">
    <span class="symbol">${icon(symbol)}</span>
    <div class="metric-data"><div class="metric-label">${esc(label)}${icon("next")}</div>
    <div class="metric-value"><strong>${esc(value)}</strong>${count}<span>${esc(detail)}</span></div></div></a>`;
  }
  const applied = s.hosts.paused || !s.hosts.exists ? null : s.applied;
  return `<div class="stats">
  ${metric("trackers", "links", "teal", "Tracker", enabled(trackers), trackers.length, trackers.length ? "已启用" : "待添加")}
  ${metric("sources", "globe", issues ? "amber" : "blue", "Hosts 订阅", good, sources.length, issues ? `${issues} 个待检查` : pending ? "待更新" : sources.length ? "正常" : cfg.hosts_sources.length ? "已停用" : "待添加")}
  ${metric("clients", "drive", "purple", "下载器", enabled(clients), clients.length, clients.length ? "已启用" : "待添加")}
  ${metric("hosts", "layers", "amber", "Hosts 记录", applied?.count ?? "—", 0, s.hosts.paused ? "已暂停" : applied ? "条" : "待写入")}
  </div>`;
}

function network() {
  const { cfg, run: s } = state;
  const rows = ["4", "6"]
    .map((family) => {
      const on = cfg.cloudflare["ipv" + family];
      const v = on ? s.speed[family] : null;
      const latency = Number.isFinite(v?.ms) ? `<b>${esc(v.ms)}</b> ms` : "";
      const speed = v?.mbps > 0 ? `<small>${esc(v.mbps)} MB/s</small>` : "";
      const copy = v ? control("复制 IPv" + family + " 地址", "copy-ip", "copy", v.ip) : "";
      return `<div class="ip-row ${on ? "" : "off"}">
     <span class="protocol">IPv${family}</span>
     <div class="ip-data">
       ${
         v
           ? `<div class="address"><strong class="mono">${addressText(v.ip)}</strong>${copy}</div>
       <small>优选于 ${stamp(v.time)}</small>`
           : on
             ? "<strong>等待首次优选</strong>"
             : "<strong>未启用</strong>"
       }
     </div>
     <div class="latency">${v ? latency + speed : on ? pill("待测速") : jump("settings", "去设置")}</div>
   </div>`;
    })
    .join("");
  return panel(
    "Cloudflare 优选",
    `<div class="ip-list">${rows}</div>` +
      (!s.cfst.available ? '<p class="warning-data">未找到 CFST 程序，仍可单独更新订阅。</p>' : ""),
    run("speed", "立即优选", "mini"),
    "ip-card",
    "speed",
  );
}

function schedule() {
  const rows = nextTasks()
    .map(({ kind, at }) => {
      const label = { speed: "IP 优选", sources: "更新订阅", import: "导入 Tracker" }[kind];
      const symbol = { speed: "speed", sources: "globe", import: "down" }[kind];
      return `<div class="task-plan">
    <span class="plan-icon">${icon(symbol)}</span>
    <span class="plan-label">${label}</span>
    <span class="plan-time">${at ? stamp(at) : "未启用"}</span>
    ${control("立即" + label, "run", "play", kind)}
  </div>`;
    })
    .join("");
  return panel(
    "定时任务",
    `<div class="schedule">${rows}</div>`,
    jump("settings", "设置"),
    "schedule-card",
    "clock",
  );
}

function history() {
  const jobs = latest();
  const text = { success: "成功", failed: "未完成", partial: "部分完成" };
  const tone = { success: "good", failed: "bad", partial: "warn" };
  const rows = jobs
    .map((h) => {
      const duration = h.finished - h.started;
      const elapsed =
        Number.isFinite(duration) && duration >= 0
          ? duration < 1
            ? "< 1 秒"
            : duration < 60
              ? Math.round(duration) + " 秒"
              : Math.floor(duration / 60) + " 分 " + Math.floor(duration % 60) + " 秒"
          : "";
      return `<details class="task-row">
     <summary>
       <span class="task-name">${esc(kinds[h.kind])}</span>
       ${pill(text[h.status] || "待运行", tone[h.status])}
       <span class="duration">${esc(elapsed)}</span>
       ${stamp(h.finished)}${icon("more")}
     </summary>
     <p>${esc(h.message)}</p>
   </details>`;
    })
    .join("");
  return panel(
    "最近任务",
    jobs.length
      ? `<div class="history">${rows}</div>`
      : empty("timeline", "暂无任务记录", "运行一次更新后，可在这里查看结果和耗时。"),
    jump("logs", "查看日志"),
    "history-card",
    "timeline",
  );
}

function sourceSummary() {
  const enabled = sourceRows()
    .filter((x) => x.item.enable)
    .sort((a, b) => Number(hasAlert(b)) - Number(hasAlert(a)));
  const rows = enabled
    .slice(0, 5)
    .map(
      ({ item, result }) =>
        `<div class="feed-row">${sourceIcon(item.profile)}<b title="${esc(item.name)}">${esc(item.name)}</b>
     <span>${result.last_success ? esc(result.count) + " 个域名" : "—"}</span>${health(result.status)}</div>`,
    )
    .join("");
  return panel(
    "订阅状态",
    rows
      ? `<div class="feed-list">${rows}</div>`
      : empty("rss", "没有启用的订阅", "可添加自己的地址或使用内置预设。", jump("sources", "管理订阅")),
    jump("sources", "管理订阅"),
    "feeds-card",
    "globe",
  );
}

export function overview() {
  const paused = state.run.hosts.paused;
  const hero = `<div class="hero">
  <img src="/static/stack.svg" alt="" width="680" height="308" class="hero-art">
  <div class="hero-copy">
   <div id="activity"></div>
   <div class="actions">
     ${paused ? button("恢复写入", "resume", "play", "accent") : run("all", "全部更新", "accent")}
     ${run("sources", "仅更新订阅", "glass")}
   </div>
  </div></div>`;
  return `<div class="overview"><section class="cover">${hero}${summary()}</section>
  ${network()}${schedule()}${history()}${sourceSummary()}</div>`;
}
