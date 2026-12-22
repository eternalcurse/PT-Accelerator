const form = document.querySelector("#login");
const error = document.querySelector("#error");
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button");
  button.disabled = true;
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
  error.hidden = false;
});
