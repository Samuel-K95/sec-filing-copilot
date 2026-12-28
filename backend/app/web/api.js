async function csrfToken() {
  const response = await fetch("/v1/auth/csrf", { credentials: "same-origin" });
  const payload = await response.json();
  return payload.csrf_token;
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (method !== "GET" && method !== "HEAD") {
    headers["X-CSRF-Token"] = await csrfToken();
    if (!headers["Content-Type"] && options.body) {
      headers["Content-Type"] = "application/json";
    }
  }
  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
  });
  return response;
}

async function apiJson(path, options = {}) {
  const response = await api(path, options);
  const payload = await response.json().catch(() => ({ detail: response.statusText }));
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail || payload));
  }
  return payload;
}

function showError(node, message) {
  if (!node) return;
  node.textContent = message;
  node.classList.remove("hidden");
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
