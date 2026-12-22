import { $, api, button, check, dialog, field, options, state, toast, when } from "./ui.js";
import { profiles } from "./views.js";

const lines = (s) =>
  String(s || "")
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
const textArea = { type: "textarea", optional: true };
export function sourceDialog(item, save) {
  const o = item || { enable: true, name: "", url: "", profile: "custom", mirrors: [], domains: [] };
  const presets = state.cfg.source_presets;
  const templates = {
    "": "自定义订阅",
    ...Object.fromEntries(presets.map((source) => [source.id, source.name])),
  };
  const form = dialog(
    item ? "编辑订阅" : "添加订阅",
    (!item && presets.length ? options("从预设填入", "preset", templates, "") : "") +
      field("名称", "name", o.name, { attrs: 'maxlength="100" autofocus' }) +
      field("订阅地址", "url", o.url, { type: "url", placeholder: "https://example.org/hosts" }) +
      field("备用地址", "mirrors", o.mirrors.join("\n"), {
        ...textArea,
        attrs: 'rows="2"',
        hint: "每行一个，最多 5 个。主地址不可用时依次尝试。带隐藏参数的地址可原样保留。",
      }) +
      options("域名范围", "profile", profiles, o.profile) +
      `<div id="custom-domains">${field("仅允许这些域名及子域名", "domains", o.domains.join("\n"), {
        ...textArea,
        attrs: 'rows="2"',
        hint: "每行一个域名。留空时请确认信任该订阅提供的全部站点。",
      })}</div>` +
      check("enable", "启用订阅", o.enable),
    (v) =>
      save(item ? `hosts-sources/${item.id}` : "hosts-sources", item ? "PATCH" : "POST", {
        name: v.name.trim(),
        url: v.url.trim(),
        profile: v.profile,
        enable: !!v.enable,
        domains: lines(v.domains),
        mirrors: lines(v.mirrors),
      }),
  );
  const update = () => {
    $("#custom-domains").hidden = form.elements.profile.value !== "custom";
  };
  if (form.elements.preset)
    form.elements.preset.onchange = () => {
      const chosen = presets.find((p) => p.id === form.elements.preset.value) || o;
      for (const key of ["name", "url", "profile"]) form.elements[key].value = chosen[key];
      for (const key of ["mirrors", "domains"]) form.elements[key].value = chosen[key].join("\n");
      update();
    };
  form.elements.profile.onchange = update;
  update();
}

export function trackerDialog(save) {
  dialog(
    "添加 Tracker",
    field("域名或 Tracker 地址", "domains", "", {
      type: "textarea",
      attrs: 'rows="5" autofocus',
      placeholder: "tracker.example.org\nhttps://tracker.example.com:8443/announce",
      hint: "每行一个。只记录域名，路径和端口会自动去除。",
    }),
    (data) => save("batch-add-domains", "POST", { domains: lines(data.domains) }),
    "添加",
  );
}

export function whitelistDialog(save) {
  dialog(
    "Cloudflare 白名单",
    field("受信任的站点", "domains", state.cfg.cloudflare_domains.join("\n"), {
      ...textArea,
      attrs: 'rows="6"',
      placeholder: "example.org",
      hint: "每行一个域名。白名单中的域名及其子域名会直接采用优选 IP，请确认这些站点使用 Cloudflare。",
    }),
    (data) => save("cloudflare-domains", "PUT", { domains: lines(data.domains) }),
  );
}

export function customDialog(save) {
  const raw = state.cfg.custom_hosts
    .map((item) => `${item.enable ? "" : "# "}${item.ip}  ${item.domain}`)
    .join("\n");
  dialog(
    "编辑固定记录",
    field("固定 Hosts", "rows", raw, {
      ...textArea,
      attrs: 'rows="8"',
      placeholder: "192.168.1.5  nas.home\n2001:db8::1  nas.home",
      hint: "每行一个 IP 和域名，行首添加 # 可临时停用。IPv4 和 IPv6 可以同时保留。",
    }),
    (data) => {
      const items = lines(data.rows).map((s, i) => {
        const parts = s.replace(/^#\s*/, "").split(/\s+/);
        if (parts.length !== 2) throw new Error(`第 ${i + 1} 行请填写 IP 和域名`);
        return { ip: parts[0], domain: parts[1], enable: !s.startsWith("#") };
      });
      return save("custom-hosts", "PUT", items);
    },
  );
}

function clientData(v, item) {
  const data = {
    name: v.name.trim(),
    type: v.type,
    host: v.host.trim(),
    port: Number(v.port),
    username: v.username,
    use_https: !!v.use_https,
    enable: !!v.enable,
    path: v.path || "/transmission/rpc",
  };
  for (const field of ["password", "api_key"]) {
    if (v["clear_" + field]) data[field] = "";
    else if (v[field] || !item) data[field] = v[field] || "";
  }
  return data;
}
export function clientDialog(item, save) {
  const c = item || {
    name: "",
    host: "",
    port: 8080,
    type: "qbittorrent",
    enable: true,
    path: "/transmission/rpc",
  };
  const secret = (label, key, has) =>
    field(label, key, "", {
      type: "password",
      optional: true,
      attrs: 'autocomplete="new-password"',
      placeholder: has ? "已保存，留空不修改" : "选填",
    }) + (has ? check("clear_" + key, "清除已保存的" + label, false) : "");
  const form = dialog(
    item ? "编辑下载器" : "添加下载器",
    `<div class="twocol">${field("名称", "name", c.name, { attrs: 'autofocus maxlength="100"' })}
     ${options("类型", "type", { qbittorrent: "qBittorrent", transmission: "Transmission" }, c.type)}</div>
     <div class="twocol asym">${field("主机地址", "host", c.host, { placeholder: "例如 192.168.1.10" })}
     ${field("端口", "port", c.port, { type: "number", attrs: 'min="1" max="65535"' })}</div>
     <div class="choices">${check("use_https", "使用 HTTPS", c.use_https)}${check("enable", "启用下载器", c.enable)}</div>
     ${field("用户名", "username", c.username, { optional: true, attrs: 'autocomplete="off"' })}
     ${secret("密码", "password", c.has_password)}
     <div id="qb-fields" class="stack">${secret("API Key", "api_key", c.has_api_key)}
       <small>qBittorrent 5.2 及以上可直接使用 API Key，优先于账号密码。</small></div>
     <div id="tr-fields">${field("RPC 路径", "path", c.path, { optional: true })}</div>`,
    (v) =>
      save(
        item ? `torrent-clients/${item.id}` : "torrent-clients",
        item ? "PATCH" : "POST",
        clientData(v, item),
      ),
    "保存",
    button("测试连接", "test-draft", "heart"),
  );
  const update = () => {
    const qb = form.elements.type.value === "qbittorrent";
    $("#qb-fields").hidden = !qb;
    $("#tr-fields").hidden = qb;
    if (!item && ["8080", "9091"].includes(form.elements.port.value))
      form.elements.port.value = qb ? "8080" : "9091";
  };
  update();
  form.elements.type.onchange = update;
  const test = $('[data-action="test-draft"]', form);
  test.onclick = async () => {
    if (!form.reportValidity()) return;
    const info = $("#form-status");
    info.hidden = false;
    info.className = "muted";
    info.textContent = "正在测试连接…";
    test.disabled = true;
    try {
      const v = clientData(Object.fromEntries(new FormData(form)), item);
      const answer = await api("test-client-connection", "POST", { ...v, id: item?.id });
      info.textContent = answer.message;
      info.className = answer.success ? "success-text" : "error";
    } catch (e) {
      info.className = "error";
      info.textContent = e.message;
    } finally {
      test.disabled = false;
    }
  };
}

export function recoverDialog(save) {
  const names = state.run.hosts.backups;
  if (!names.length) return toast("当前没有可用备份", true);
  const choices = {};
  names
    .sort()
    .reverse()
    .forEach((name) => {
      if (name === "hosts-original.bak") return;
      const seconds = Number(name.match(/(\d+)\.bak$/)?.[1]) / 1e9;
      choices[name] = seconds ? `自动备份 · ${when(seconds, true)} · ${name.slice(-9, -4)}` : name;
    });
  if (names.includes("hosts-original.bak")) choices["hosts-original.bak"] = "首次启动时的管理区";
  dialog(
    "恢复 Hosts 备份",
    options("选择备份", "backup", choices, Object.keys(choices)[0]) +
      '<p class="description">只恢复选中的管理区，保留系统和其他程序的记录。恢复后暂停写入，重新开启时将按当前配置生成。</p>',
    (v) => save("hosts/recover", "POST", { backup: v.backup }),
    "恢复并暂停",
    "",
    true,
  );
}

export async function saveSettings(form, save) {
  const v = Object.fromEntries(new FormData(form));
  if (!v.ipv4 && !v.ipv6) throw new Error("请至少选择一个测速协议");
  const plan = (key) => ({ enable: !!v[key], cron: v[key + "_cron"].trim() });
  await save("settings", "POST", {
    cloudflare: {
      ...plan("cloudflare"),
      ipv4: !!v.ipv4,
      ipv6: !!v.ipv6,
      download: !!v.download,
      additional_args: v.additional_args.trim(),
    },
    subscriptions: { ...plan("subscriptions"), cache_days: Number(v.cache_days) },
    auto_import: plan("auto_import"),
  });
}

export async function saveAccount(form, save) {
  const v = Object.fromEntries(new FormData(form));
  if (v.new_password !== v.confirm_password) throw new Error("两次新密码不一致");
  delete v.confirm_password;
  await save("auth/config", "POST", v);
}
