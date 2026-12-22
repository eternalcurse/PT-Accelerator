// Run from the repo with a dev virtualenv and Playwright installed outside the image.
const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const path = require("node:path");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const out = process.env.PTA_SCREENSHOTS || "test-results";
const entry =
  process.env.PTA_PYTHON || (process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const password = randomBytes(16).toString("hex");
fs.mkdirSync(out, { recursive: true });
const server = spawn(
  entry,
  [
    "-m",
    "uvicorn",
    "ui_fixture:app",
    "--app-dir",
    "tests",
    "--host",
    "127.0.0.1",
    "--port",
    "0",
    "--no-access-log",
  ],
  {
    windowsHide: true,
    env: { ...process.env, PTA_ADMIN_PASSWORD: password, PTA_ADMIN_PASSWORD_FILE: "", TZ: "Asia/Shanghai" },
  },
);
const ready = new Promise((resolve, reject) => {
  const timeout = setTimeout(() => reject(Error("Server did not start")), 30000);
  server.stderr.on("data", (s) => {
    const match = s.toString().match(/http:\/\/127\.0\.0\.1:\d+/);
    if (match) {
      clearTimeout(timeout);
      resolve(match[0]);
    } else if (!s.toString().includes("INFO:")) console.error(s.toString());
  });
  server.on("error", reject);
  server.on("exit", (code) => {
    clearTimeout(timeout);
    reject(Error("Server exited: " + code));
  });
});

(async () => {
  let browser;
  try {
    const url = await ready;
    browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined });
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: "zh-CN" });
    page.setDefaultTimeout(7500);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => {
      if (!r.url().startsWith(url)) errors.push("External request");
    });
    const click = (action) => page.locator(`[data-action="${action}"]:visible`).first().click();
    const input = (name, value) => page.locator(`[name="${name}"]:visible`).first().fill(value);
    const shot = async (name) => page.screenshot({ path: path.join(out, name + ".png"), fullPage: true });
    const navigate = async (id) => {
      await page.evaluate((id) => {
        location.hash = id;
      }, id);
      await page.waitForSelector(`#nav a[aria-current][href="#${id}"]`, { state: "attached" });
    };
    const submit = async () => {
      await page.locator("#modal-form [type=submit]").click();
      await page.waitForSelector("dialog[open]", { state: "detached" });
    };
    const idle = async () => {
      await page.waitForFunction(async () => {
        const s = await (await fetch("/api/status")).json();
        return !s.scheduler.active && !s.scheduler.pending.length;
      });
    };
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    // Capture copies inside this disposable context, never touch the desktop clipboard.
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "clipboard", {
        value: {
          writeText: async (value) => {
            window.copiedText = value;
          },
        },
      });
    });
    await page.goto(url);
    await page.waitForSelector("#login");
    await shot("login");
    const theme = page.locator("[data-theme-switch]");
    const currentTheme = () => page.locator("html").getAttribute("data-theme");
    const checkBrand = async (dark, login = false) => {
      const mark = "/static/mark" + (dark ? "-dark" : "") + ".svg";
      assert.equal(await page.locator('link[rel="icon"]').getAttribute("href"), mark);
      assert.equal(await page.locator(".brand img").getAttribute("src"), login ? "/static/mark-dark.svg" : mark);
      await page.waitForFunction(() =>
        [".brand img", ".hero-art, .login-stack"].every((selector) => {
          const img = document.querySelector(selector);
          return img?.complete && img.naturalWidth > 0;
        }),
      );
    };
    await checkBrand(false, true);
    await page.emulateMedia({ colorScheme: "dark" });
    await page.waitForSelector('html[data-theme="dark"]');
    await checkBrand(true, true);
    await theme.click();
    assert.equal(await currentTheme(), "light");
    await page.locator("#password-toggle").click();
    assert.equal(await page.locator("#login-password").getAttribute("type"), "text");
    await page.locator("#password-toggle").click();
    assert.equal(await page.locator("#login-password").getAttribute("type"), "password");
    await input("password", password);
    await page.locator("#login button[type=submit]").click();
    await page.waitForSelector(".stats");
    assert.equal(await currentTheme(), "light");
    assert.match(await page.locator("#activity").innerText(), /准备就绪/);
    await checkBrand(false);
    await shot("fresh");
    await navigate("clients");
    await click("client-edit");
    await input("name", "qBittorrent · NAS");
    await input("host", "nas.example.org");
    await input("api_key", "sample-browser-key");
    await submit();
    await page.getByText("qBittorrent · NAS").waitFor();
    await navigate("trackers");
    await click("tracker-add");
    await input("domains", "tracker.example.org:8080\nhttps://another.example.org/announce?passkey=secret");
    await submit();
    await page.locator("#tracker-list b").first().waitFor();
    await inputSearch();
    async function inputSearch() {
      await page.locator("#search").fill("another");
      assert.equal(await page.locator("#tracker-list tbody tr").count(), 1);
      await page.locator("#search").fill("");
    }
    await navigate("settings");
    const schedule = page.locator('[name="auto_import_cron"]');
    const originalPlan = await schedule.inputValue();
    await schedule.fill("0 6 * * *");
    assert.match(await page.locator(".plan small").last().textContent(), /06:00/);
    await schedule.fill(originalPlan);
    await page.locator('[name="ipv6"]').check();
    await input("additional_args", "-n 50 -tl 250");
    await page.locator("#settings-form button[type=submit]").click();
    await page.locator("#settings-form code").filter({ hasText: "-n 50" }).waitFor();
    await page.waitForSelector("#toast", { state: "hidden" });
    await shot("settings");
    await navigate("sources");
    await click("source-edit");
    await page.locator('[name="preset"]').selectOption("kekylin");
    assert.equal(await page.locator('[name="profile"]').inputValue(), "both");
    assert.match(await page.locator('[name="url"]').inputValue(), /kekylin/);
    await page.locator('[name="preset"]').selectOption("");
    await input("name", "自建订阅");
    await input("url", "https://example.org/test");
    await input("mirrors", "https://example.org/backup");
    await submit();
    await page.getByText("自建订阅").waitFor();
    await idle();
    await click("source-test");
    await page.locator("#toast").filter({ hasText: "验证通过" }).waitFor();
    await page.waitForSelector("#toast", { state: "hidden", timeout: 15000 });
    await page.reload();
    await page.getByText("自建订阅").waitFor();
    await shot("sources");
    const sourceRows = page.locator("#source-list tbody tr");
    const count = await sourceRows.count();
    const search = page.locator("#source-search");
    await search.fill("EXAMPLE.ORG/backup");
    assert.equal(await sourceRows.count(), 1);
    await search.fill("");
    await page.locator(".filters [data-id=attention]").click();
    assert.equal(await sourceRows.count(), 0);
    await page.locator(".filters [data-id=all]").click();
    assert.equal(await sourceRows.count(), count);
    await navigate("hosts");
    await click("custom");
    await input("rows", "192.168.1.9  my.home");
    await submit();
    await idle();
    await page.reload();
    await page.getByText(/my\.home/).waitFor();
    const file = page.locator("#file-search");
    await file.fill("MY.HOME");
    assert.equal(await page.locator(".code-line").count(), 1);
    await click("copy");
    const copied = await page.evaluate(() => window.copiedText);
    assert.match(copied, /192\.168\.1\.9\s+my\.home/);
    assert(!copied.includes("nas.example"));
    await file.fill("no-match.example");
    assert(await page.locator("#file-empty").isVisible());
    await file.fill("");
    await click("pause");
    await submit();
    await page.locator("#alerts").filter({ hasText: "已暂停写入" }).waitFor();
    await page.getByText(/192\.168\.1\.1 nas\.example/).waitFor();
    assert(!(await page.locator("#contents").textContent()).includes("my.home"));
    await click("resume");
    await submit();
    await idle();
    await navigate("overview");
    await page.locator('[data-id="all"]').click();
    await idle();
    await page.waitForSelector(".history");
    await page.waitForSelector("#toast", { state: "hidden", timeout: 15000 });
    await page.reload();
    await page.getByText("104.16.210.29").first().waitFor();
    await shot("overview");
    await theme.click();
    await page.reload();
    await page.waitForSelector(".history");
    assert.equal(await currentTheme(), "dark");
    await checkBrand(true);
    await shot("dark");
    await page.locator(".task-row summary").first().click();
    assert(await page.locator(".task-row[open] p").first().isVisible());
    await page.locator(".task-row summary").first().click();
    await theme.click();
    await page.locator(".ip-row [data-action=copy-ip]").first().click();
    assert.equal(await page.evaluate(() => window.copiedText), "104.16.210.29");
    await page.waitForSelector("#toast", { state: "hidden" });
    // A cached subscription should lead directly to the relevant filter.
    await page.route("**/api/status", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      Object.values(data.sources)[0].status = "cached";
      await route.fulfill({ response, json: data });
    });
    await page.reload();
    await page.locator("[data-attention]").click();
    await page.waitForSelector("#source-list tbody tr");
    assert.equal(await sourceRows.count(), 1);
    assert.match(await sourceRows.innerText(), /使用缓存/);
    await page.unroute("**/api/status");
    await navigate("overview");
    await page.setViewportSize({ width: 390, height: 844 });
    for (const key of [
      "overview",
      "sources",
      "trackers",
      "clients",
      "hosts",
      "settings",
      "logs",
      "account",
    ]) {
      await navigate(key);
      await page.waitForTimeout(100);
      assert(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        key + " overflows",
      );
      assert(
        await page.evaluate(() =>
          Array.from(document.querySelectorAll(".table-wrap")).every(
            (t) => t.scrollWidth <= t.clientWidth + 1,
          ),
        ),
        key + " table scroll",
      );
      for (const width of [320, 390, 768, 850, 1024]) {
        await page.setViewportSize({ width, height: 844 });
        assert(
          await page.evaluate(
            () =>
              document.documentElement.scrollWidth <= innerWidth + 1 &&
              [
                ...document.querySelectorAll(
                  ".panel,.topbar,.table-wrap,.toolbar,#contents,.actions,tbody tr,.metric",
                ),
              ].every((el) => el.scrollWidth <= el.clientWidth + 1),
          ),
          key + " overflow at " + width,
        );
      }
      await page.setViewportSize({ width: 390, height: 844 });
      await shot("mobile-" + key);
    }
    await click("menu");
    assert(await page.locator(".workspace").evaluate((el) => el.inert));
    await page.keyboard.press("Escape");
    assert(await page.locator("#menu").evaluate((el) => el === document.activeElement));
    await click("menu");
    await page.locator('#nav a[href="#overview"]').click();
    await page.waitForSelector(".stats");
    await page.locator("#identity").click();
    await page.keyboard.press("Escape");
    assert(!(await page.locator("#profile").evaluate((el) => el.open)));
    await page.locator("#identity").click();
    await click("logout");
    await page.waitForSelector("#login");
    assert.deepEqual(errors, []);
    console.log("Browser flow passed on desktop and mobile with no external assets.");
  } catch (error) {
    const p = browser?.contexts()?.[0]?.pages()?.[0];
    if (p) await p.screenshot({ path: path.join(out, "failure.png") }).catch(() => {});
    throw error;
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
