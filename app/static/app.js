// Sends changes to the API, then loads a page so that it shows saved data.
async function send(method, url, body, then = location.pathname) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.ok) {
    location.assign(then);
    return true;
  }
  const { detail } = await response.json();
  document.querySelector("#message").textContent =
    typeof detail === "string" ? detail : "Please check the details and try again.";
  return false;
}

document.querySelectorAll("form").forEach((form) => {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const { sendTo, then } = form.dataset;
    send("POST", sendTo, Object.fromEntries(new FormData(form)), then);
  });
});

document.querySelector("#sign-out")?.addEventListener("click", () => {
  send("POST", "/api/logout", {}, "/login");
});

document.querySelectorAll("[data-release]").forEach((row) => {
  let savedStatus = row.querySelector("select").value;
  row.addEventListener("change", async ({ target }) => {
    const value = target.type === "checkbox" ? target.checked : target.value;
    const saved = await send("PATCH", `/api/releases/${row.dataset.release}`, {
      [target.name]: value,
    });
    if (!saved) {
      if (target.type === "checkbox") target.checked = !value;
      else target.value = savedStatus;
    }
  });
});
