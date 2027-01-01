// Sends form changes to the API, then reloads so the page shows saved data.
async function send(method, url, body) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.ok) {
    location.reload();
    return true;
  }
  const { detail } = await response.json();
  document.querySelector("#message").textContent =
    typeof detail === "string" ? detail : "Please check the details and try again.";
  return false;
}

document.querySelector("#new-release").addEventListener("submit", (event) => {
  event.preventDefault();
  send("POST", "/api/releases", Object.fromEntries(new FormData(event.target)));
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
