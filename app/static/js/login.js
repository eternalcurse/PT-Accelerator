import { $, icon } from "./ui.js";
$("#username-icon").innerHTML = icon("user");
$("#lock-icon").innerHTML = icon("lock");
const toggle = $("#password-toggle");
const password = $("#login-password");
toggle.innerHTML = icon("eye");
toggle.addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  toggle.setAttribute("aria-pressed", String(show));
  toggle.setAttribute("aria-label", show ? "隐藏密码" : "显示密码");
  toggle.innerHTML = icon(show ? "hide" : "eye");
});
const form = document.querySelector("#login");
const error = document.querySelector("#error");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "正在登录…";
  error.hidden = true;
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-PTA-Request": "1" },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    });
    if (res.ok) {
      location.replace("/");
      return;
    }
    error.textContent = (await res.json()).detail || "登录失败，请重试";
  } catch {
    error.textContent = "暂时无法连接服务，请稍后重试";
  }
  button.disabled = false;
  button.textContent = "登录";
  error.hidden = false;
});
