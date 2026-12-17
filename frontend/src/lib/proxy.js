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
  "origin",
  "referer",
  "user-agent",
  "x-csrftoken",
  "x-requested-with",
];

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
  const targetUrl = `${backendOrigin}${url.pathname}${url.search}`;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const val = request.headers.get(name);
    if (val) headers.set(name, val);
  }

  const clientIp =
    request.headers.get("x-forwarded-for") ||
    request.headers.get("x-real-ip") ||
    "";
  if (clientIp) headers.set("x-forwarded-for", clientIp);

  const hostHeader = request.headers.get("host");
  if (hostHeader) headers.set("x-forwarded-host", hostHeader);
  const protoHeader = request.headers.get("x-forwarded-proto") || url.protocol.replace(":", "");
  if (protoHeader) headers.set("x-forwarded-proto", protoHeader);

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";
  const body = hasBody ? await request.arrayBuffer() : undefined;

  let upstream;
  try {
    upstream = await fetch(targetUrl, {
      method,
      headers,
      body: hasBody && body.byteLength > 0 ? body : undefined,
      redirect: "manual",
    });
  } catch {
    return Response.json(
      { ok: false, error: "Backend API is temporarily unreachable." },
      { status: 502 }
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
  return new Response(respBody, {
    status: upstream.status,
    headers: outHeaders,
  });
}
