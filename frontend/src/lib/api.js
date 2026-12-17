export function getCsrfToken() {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

export async function ensureCsrf() {
  if (getCsrfToken()) return;
  await fetch("/api/auth/csrf/", { credentials: "include" });
}

export async function apiFetch(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD" && !getCsrfToken()) {
    await ensureCsrf();
  }

  const headers = new Headers(options.headers || {});
  if (method !== "GET" && method !== "HEAD") {
    const token = getCsrfToken();
    if (token) headers.set("X-CSRFToken", token);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let resp = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "include",
  });

  if (resp.status === 403 && method !== "GET" && method !== "HEAD") {
    await fetch("/api/auth/csrf/", { credentials: "include" });
    const freshToken = getCsrfToken();
    if (freshToken) {
      headers.set("X-CSRFToken", freshToken);
      resp = await fetch(path, {
        ...options,
        method,
        headers,
        credentials: "include",
      });
    }
  }

  let data;
  try {
    data = await resp.json();
  } catch {
    if (resp.status === 413) {
      data = {
        ok: false,
        error: "Uploaded photos exceed the 4.5 MB request limit. Please select fewer or smaller images.",
      };
    } else if (resp.status === 403) {
      data = {
        ok: false,
        error: "Security verification (CSRF) failed. Please refresh the page and try again.",
      };
    } else if (resp.status === 404) {
      data = {
        ok: false,
        error: "Backend endpoint not found (404). Deploy the latest backend commit and run migrations.",
      };
    } else if (resp.status >= 502) {
      data = {
        ok: false,
        error: "Backend service is starting up or temporarily unreachable. Please retry in a few seconds.",
      };
    } else {
      data = { ok: false, error: "Invalid server response." };
    }
  }
  return { status: resp.status, ok: resp.ok && data.ok !== false, data };
}
