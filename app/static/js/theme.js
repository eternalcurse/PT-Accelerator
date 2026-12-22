// Set the palette before CSS loads. Keep credentials and NAS configuration out of browser storage.
(() => {
  const key = "pta-color";
  const scheme = matchMedia("(prefers-color-scheme: dark)");
  let choice;
  try {
    choice = localStorage.getItem(key);
  } catch {
    /* private browsing */
  }
  function apply() {
    const dark = choice === "dark" || (choice !== "light" && scheme.matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.querySelector('meta[name="theme-color"]').content = dark ? "#0d1520" : "#f4f6fa";
    const mark = dark ? "/static/mark-dark.svg" : "/static/mark.svg";
    document.querySelector('link[rel="icon"]').href = mark;
    const logo = document.querySelector("#sidebar .brand img");
    if (logo) logo.src = mark;
    for (const el of document.querySelectorAll("[data-theme-switch]")) {
      el.title = dark ? "切换到浅色模式" : "切换到深色模式";
      el.setAttribute("aria-label", el.title);
      el.innerHTML =
        '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="' +
        (dark
          ? "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"
          : "M20.8 14A9 9 0 0 1 10 3.2a9 9 0 1 0 10.8 10.8Z") +
        '"/></svg>';
    }
  }
  apply();
  document.addEventListener("DOMContentLoaded", apply);
  document.addEventListener("click", (e) => {
    if (!e.target.closest("[data-theme-switch]")) return;
    choice = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(key, choice);
    } catch {
      /* keep the choice for this page */
    }
    apply();
  });
  scheme.addEventListener?.("change", apply);
  window.addEventListener("storage", (e) => {
    if (e.key === key) {
      choice = e.newValue;
      apply();
    }
  });
})();
