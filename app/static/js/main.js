import { $, api, button, confirmAction, empty, pages, state, toast } from "./ui.js";
import {
  copyContents,
  filterContents,
  filterRows,
  header,
  progress,
  render,
  scheduleLabel,
  shell,
} from "./views.js";
import {
  clientDialog,
  customDialog,
  recoverDialog,
  sourceDialog,
  trackerDialog,
  whitelistDialog,
  saveSettings,
  saveAccount,
} from "./forms.js";

let generation = 0;
let watching = false;
let timer;
const isBusy = (s) => s.scheduler.active || s.scheduler.pending.length;
const lastTask = (s) => Object.values(s.scheduler.history).sort((a, b) => b.finished - a.finished)[0];

async function load() {
  const current = ++generation;
  const [config, status] = await Promise.all([api("config"), api("status")]);
  if (current !== generation) return;
  state.cfg = config;
  state.run = status;
  await render();
}
async function save(path, method, data) {
  const result = await api(path, method, data);
  if (result.message) toast(result.message);
  await load();
}
async function job(id) {
  const prior = lastTask(state.run)?.finished;
  const result = await api("run/" + id, "POST");
  toast(result.status === "running" ? "任务已在运行" : result.message);
  const current = await api("status");
  if (lastTask(current)?.finished !== prior && !isBusy(current)) {
    const latest = lastTask(current);
    toast(latest.message, latest.status !== "success");
    if (!["settings", "account"].includes(state.page)) return load();
  }
  state.run = current;
  header();
  watch();
}
async function poll() {
  if (!state.run || watching || document.hidden) return;
  const current = generation;
  watching = true;
  try {
    const next = await api("status");
    if (current !== generation) return;
    const latest = lastTask(next);
    const completed = latest && latest.finished !== lastTask(state.run)?.finished;
    const end = isBusy(state.run) && !isBusy(next);
    state.run = next;
    if (completed) toast(latest.message, latest.status !== "success");
    if ((end || completed) && !["settings", "account"].includes(state.page)) {
      const search = $("#search, #source-search, #file-search");
      const focus = search && search === document.activeElement ? search.selectionStart : null;
      await load();
      const nextSearch = $("#search, #source-search, #file-search");
      if (focus !== null && nextSearch) {
        nextSearch.focus();
        nextSearch.setSelectionRange(focus, focus);
      }
    } else progress();
  } catch {
    toast("管理服务连接中断，稍后自动重试", true);
  } finally {
    watching = false;
  }
}
function watch() {
  clearTimeout(timer);
  timer = setTimeout(
    async () => {
      await poll();
      watch();
    },
    state.run && isBusy(state.run) ? 1400 : 6000,
  );
}

function nav(open) {
  const closing = document.body.classList.contains("nav-open") && !open;
  document.body.classList.toggle("nav-open", open);
  $(".workspace").inert = open;
  $("#sidebar").inert = !open && matchMedia("(max-width: 900px)").matches;
  if (open) $("#drawer-close").focus();
  else if (closing) $("#menu").focus();
  $("#scrim").hidden = !open;
  $("#menu").setAttribute("aria-expanded", String(open));
}
async function navigate() {
  nav(false);
  $("#profile").open = false;
  const key = location.hash.slice(1);
  state.page = Object.hasOwn(pages, key) ? key : "overview";
  window.scrollTo(0, 0);
  try {
    await load();
  } catch (err) {
    if (state.run) return toast(err.message, true);
    $("#view").setAttribute("aria-busy", "false");
    $("#view").innerHTML = empty(
      "warning",
      "暂时无法读取配置",
      err.message,
      button("重新加载", "refresh", "refresh", "primary"),
    );
  }
}

async function act(action, id) {
  if (action === "menu") return nav(true);
  if (action === "close-nav") return nav(false);
  if (action === "cancel") return $("#modal").close();
  if (action === "refresh") return load();
  if (action === "source-filter") {
    state.sourceFilter = id;
    filterRows();
    return;
  }
  if (action === "logout") {
    await api("logout", "POST");
    location.replace("/login");
    return;
  }
  if (action === "copy" || action === "copy-ip") {
    const content = action === "copy-ip" ? id : copyContents();
    if (!content) return toast("没有可复制的内容");
    try {
      if (!navigator.clipboard || !window.isSecureContext) throw Error();
      await navigator.clipboard.writeText(content);
    } catch {
      const tmp = document.createElement("textarea");
      tmp.value = content;
      tmp.className = "sr-only";
      tmp.readOnly = true;
      document.body.append(tmp);
      let ok = false;
      try {
        tmp.select();
        ok = document.execCommand("copy");
      } finally {
        tmp.remove();
      }
      if (!ok) throw new Error("当前浏览器不支持一键复制，请手动选择内容");
    }
    return toast(action === "copy-ip" ? "IP 地址已复制" : "已复制");
  }
  if (action === "run") return job(id);
  const cfg = state.cfg;
  const src = cfg.hosts_sources.find((o) => o.id === id);
  const client = cfg.torrent_clients.find((o) => o.id === id);
  const tracker = cfg.trackers.find((o) => o.domain === id);
  switch (action) {
    case "source-edit":
      return sourceDialog(src, save);
    case "source-toggle":
      return save("hosts-sources/" + id, "PATCH", { enable: !src.enable });
    case "source-remove":
      return confirmAction(
        "删除订阅",
        `删除「${src.name}」及其缓存？其他订阅和固定记录会保留。`,
        () => save("hosts-sources/" + id, "DELETE"),
        "删除",
      );
    case "source-test": {
      const r = await api(`hosts-sources/${id}/test`, "POST");
      return toast(
        r.success
          ? `${src.name} · ${r.endpoint ? "备用 " + r.endpoint : "主地址"}${r.partial ? "部分可用，" : ""}验证通过 ${r.count}/${r.total} 个域名`
          : r.message,
        !r.success || r.partial,
      );
    }
    case "tracker-add":
      return trackerDialog(save);
    case "tracker-toggle":
      return save("trackers/" + id, "PATCH", { enable: !tracker.enable });
    case "tracker-remove":
      return confirmAction(
        "移除 Tracker",
        `将 ${id} 从管理区移除，并在后续自动导入时跳过？`,
        () => save("trackers/" + id, "DELETE"),
        "移除",
      );
    case "tracker-clear":
      return confirmAction(
        "清空 Tracker 列表",
        `移除全部 ${cfg.trackers.length} 个 Tracker。后续自动导入将跳过这些域名，手动添加可恢复。`,
        () => save("clear-all-trackers", "POST", { confirm: true }),
        "清空列表",
      );
    case "whitelist":
      return whitelistDialog(save);
    case "client-edit":
      return clientDialog(client, save);
    case "client-toggle":
      return save("torrent-clients/" + id, "PATCH", { enable: !client.enable });
    case "client-remove":
      return confirmAction(
        "删除下载器",
        `移除「${client.name}」的连接设置？已导入的 Tracker 会保留。`,
        () => save("torrent-clients/" + id, "DELETE"),
        "删除",
      );
    case "client-test": {
      const r = await api("test-client-connection", "POST", { id });
      return toast(r.message, !r.success);
    }
    case "custom":
      return customDialog(save);
    case "recover":
      return recoverDialog(save);
    case "pause":
      return confirmAction(
        "移除管理区并暂停",
        "只移除 PT-Accelerator 添加的记录，系统记录和管理配置都会保留。随后将暂停写入，直到手动恢复。",
        () => save("hosts/recover", "POST", { backup: null }),
        "移除并暂停",
      );
    case "resume":
      return confirmAction(
        "恢复自动写入",
        "将按当前设置重新生成管理区，并允许后续任务写入 Hosts。",
        () => job("resume"),
        "恢复写入",
        false,
      );
  }
}

document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-action]");
  if (event.target.closest(".skip")) {
    event.preventDefault();
    $("#content").focus();
    return;
  }
  if (!event.target.closest("#profile summary")) $("#profile").open = false;
  if (event.target.closest("#nav a,.brand")) nav(false);
  if (event.target.closest('a[href="#sources"]') && state.page !== "sources") {
    state.sourceFilter = event.target.closest("[data-attention]") ? "attention" : "all";
    state.sourceQuery = "";
  }
  if (!target || target.dataset.action === "test-draft") return;
  const { action, id } = target.dataset;
  target.disabled = true;
  target.setAttribute("aria-busy", "true");
  try {
    await act(action, id);
  } catch (err) {
    toast(err.message, true);
  } finally {
    target.disabled = target.classList.contains("running");
    target.removeAttribute("aria-busy");
  }
});
document.addEventListener("submit", async (e) => {
  const form = e.target;
  if (!["settings-form", "account-form"].includes(form.id)) return;
  e.preventDefault();
  const submit = $('[type="submit"]', form);
  submit.disabled = true;
  try {
    if (form.id === "settings-form") await saveSettings(form, save);
    else await saveAccount(form, save);
  } catch (err) {
    toast(err.message, true);
  } finally {
    submit.disabled = false;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.matches('[list="cron-options"]')) {
    $("small", e.target.closest(".plan")).textContent = scheduleLabel(e.target.value);
  }
  if (e.target.id === "search") {
    state.search = e.target.value;
    filterRows();
  } else if (e.target.id === "source-search") {
    state.sourceQuery = e.target.value;
    filterRows();
  } else if (e.target.id === "file-search") {
    state[state.page === "logs" ? "logQuery" : "hostQuery"] = e.target.value;
    filterContents();
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "filter") {
    state.filter = e.target.value;
    filterRows();
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if ($("#profile").open) {
      $("#profile").open = false;
      $("#identity").focus();
    }
    nav(false);
  }
});
matchMedia("(max-width: 900px)").addEventListener?.("change", () => nav(false));
window.addEventListener("hashchange", navigate);
document.addEventListener("visibilitychange", poll);
shell();
navigate().then(watch);
