export function getCsrfToken() {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

export async function ensureCsrf() {
  if (getCsrfToken()) return;
  await fetch("/api/auth/csrf/", { credentials: "include" });
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function executeFetchWithCsrf(path, options, method) {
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
  return resp;
}

export async function apiFetch(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const isSafeMethod = method === "GET" || method === "HEAD";
  const maxRetries = options.noRetry ? 0 : 4;

  let resp = null;
  let networkError = false;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    networkError = false;
    try {
      resp = await executeFetchWithCsrf(path, options, method);
    } catch {
      networkError = true;
      resp = null;
    }

    const isSafeRetry = isSafeMethod && (networkError || (resp && resp.status >= 502));
    const isColdStartProxy503 = !isSafeMethod && resp && resp.status === 503;
    if ((!isSafeRetry && !isColdStartProxy503) || attempt === maxRetries) {
      break;
    }

    if (path !== "/api/health/") {
      fetch("/api/health/", { credentials: "include" }).catch(() => {});
    }
    await sleep(3000 + attempt * 1500);
  }

  if (networkError || !resp) {
    return {
      status: 0,
      ok: false,
      data: {
        ok: false,
        waking: true,
        error: "Backend service is waking up or temporarily unreachable. Please retry in a few seconds.",
      },
    };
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
        waking: true,
        error: "Backend service is starting up on Render. Please wait a few seconds and retry.",
      };
    } else {
      data = { ok: false, error: "Invalid server response." };
    }
  }
  return { status: resp.status, ok: resp.ok && data.ok !== false, data };
}
