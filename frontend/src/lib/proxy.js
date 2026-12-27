function resolveBackendOrigin() {
  const configured = (
    process.env.BACKEND_ORIGIN ||
    process.env.NEXT_PUBLIC_BACKEND_ORIGIN ||
    ""
  )
    .trim()
    .replace(/\/$/, "");
  if (configured) return configured;
  if (process.env.VERCEL === "1") return "";
  return "http://127.0.0.1:8000";
}

const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "cookie",
  "user-agent",
  "x-csrftoken",
  "x-requested-with",
];

function isSameFrontendOrigin(headerValue, expectedHost) {
  if (!headerValue || !expectedHost) return true;
  try {
    return new URL(headerValue).host.toLowerCase() === expectedHost.toLowerCase();
  } catch {
    return false;
  }
}

export async function proxyToBackend(request) {
  const backendOrigin = resolveBackendOrigin();
  if (!backendOrigin) {
    return Response.json(
      {
        ok: false,
        error: "BACKEND_ORIGIN environment variable is not configured in Vercel.",
      },
      { status: 503 }
    );
  }

  const url = new URL(request.url);
  const method = request.method.toUpperCase();
  const requestHost =
    (request.headers.get("x-forwarded-host") || request.headers.get("host") || url.host)
      .split(",")[0]
      .trim();

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const reqOrigin = request.headers.get("origin");
    const reqReferer = request.headers.get("referer");
    if (reqOrigin && !isSameFrontendOrigin(reqOrigin, requestHost)) {
      return Response.json(
        { ok: false, error: "Cross-origin request rejected." },
        { status: 403 }
      );
    }
    if (!reqOrigin && reqReferer && !isSameFrontendOrigin(reqReferer, requestHost)) {
      return Response.json(
        { ok: false, error: "Cross-origin referer rejected." },
        { status: 403 }
      );
    }
  }

  const targetUrl = `${backendOrigin}${url.pathname}${url.search}`;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const val = request.headers.get(name);
    if (val) headers.set(name, val);
  }

  // Forward verified same-origin browser requests to Django with backendOrigin
  // as Origin/Referer so CSRF token cookie checks succeed across split deploys.
  headers.set("origin", backendOrigin);
  headers.set("referer", `${backendOrigin}${url.pathname}`);

  const clientIp =
    request.headers.get("x-forwarded-for") ||
    request.headers.get("x-real-ip") ||
    "";
  if (clientIp) headers.set("x-forwarded-for", clientIp);

  if (requestHost) headers.set("x-forwarded-host", requestHost);
  const protoHeader = request.headers.get("x-forwarded-proto") || url.protocol.replace(":", "");
  if (protoHeader) headers.set("x-forwarded-proto", protoHeader);

  const hasBody = method !== "GET" && method !== "HEAD";
  const body = hasBody ? await request.arrayBuffer() : undefined;

  const timeoutMs = url.pathname === "/api/health/" ? 8500 : 18000;
  let upstream;
  try {
    upstream = await fetch(targetUrl, {
      method,
      headers,
      body: hasBody && body.byteLength > 0 ? body : undefined,
      redirect: "manual",
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    return Response.json(
      { ok: false, waking: true, error: "Backend server is waking up from idle sleep. Retrying automatically..." },
      { status: 503 }
    );
  }

  if (upstream.status >= 502) {
    return Response.json(
      { ok: false, waking: true, error: "Backend service is starting up on Render. Retrying automatically..." },
      { status: 503 }
    );
  }

  const outHeaders = new Headers();
  for (const h of [
    "content-type",
    "content-disposition",
    "cache-control",
    "etag",
    "last-modified",
    "location",
  ]) {
    const value = upstream.headers.get(h);
    if (value) outHeaders.set(h, value);
  }

  if (typeof upstream.headers.getSetCookie === "function") {
    for (const cookie of upstream.headers.getSetCookie()) {
      outHeaders.append("set-cookie", cookie);
    }
  } else {
    const rawCookie = upstream.headers.get("set-cookie");
    if (rawCookie) outHeaders.append("set-cookie", rawCookie);
  }

  const respBody = method === "HEAD" ? null : await upstream.arrayBuffer();
  const contentType = outHeaders.get("content-type") || "";
  const mapsFallback = (
    process.env.GOOGLE_MAPS_API_KEY ||
    process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY ||
    ""
  ).trim();
  if (
    mapsFallback &&
    respBody &&
    (url.pathname === "/api/auth/me/" || url.pathname === "/api/auth/csrf/") &&
    (contentType || "").includes("application/json")
  ) {
    try {
      const parsed = JSON.parse(new TextDecoder().decode(respBody));
      if (parsed?.config && !parsed.config.google_maps_api_key) {
        parsed.config.google_maps_api_key = mapsFallback;
        outHeaders.delete("content-length");
        return Response.json(parsed, {
          status: upstream.status,
          headers: outHeaders,
        });
      }
    } catch {
      // Fall through to raw upstream response if JSON parsing fails.
    }
  }

  return new Response(respBody, {
    status: upstream.status,
    headers: outHeaders,
  });
}
