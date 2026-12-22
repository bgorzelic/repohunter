// Only the GitHub App device exchange passes through Pages. No persistence,
// repository identifiers, third-party callbacks, request logging or refresh.
const origin = "https://repohunter.dev";
const clientId = "Iv23lizLjsn0Up0SmlDr"; // Public, shared with private_scan.py
const codePattern = /^[a-zA-Z0-9_-]{20,128}$/;
const reply = (body, status = 200) =>
  Response.json(body, {
    status,
    headers: {
      "Cache-Control": "private, no-store, max-age=0",
      "Cloudflare-CDN-Cache-Control": "no-store",
      "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
      "Referrer-Policy": "no-referrer",
      "X-Content-Type-Options": "nosniff",
      "Cross-Origin-Resource-Policy": "same-origin",
    },
  });
const unavailable = () => reply({ error: "unavailable" }, 502);

export async function onRequest({ request }) {
  const h = request.headers;
  if (
    request.method !== "POST" ||
    request.url !== origin + "/api/github-device" ||
    h.get("Origin") !== origin ||
    h.get("Sec-Fetch-Site") !== "same-origin" ||
    h.get("Content-Type") !== "application/json" ||
    h.get("X-RepoHunter") !== "connect" ||
    !h.has("Content-Length") ||
    Number(h.get("Content-Length")) > 200
  )
    return reply({ error: "invalid" }, 403);
  let body;
  try {
    body = await request.json();
  } catch {
    return reply({ error: "invalid" }, 400);
  }
  const start = body?.action === "start";
  if (
    !(start && Object.keys(body).length === 1) &&
    !(
      body?.action === "poll" &&
      Object.keys(body).length === 2 &&
      typeof body.code === "string" &&
      codePattern.test(body.code)
    )
  )
    return reply({ error: "invalid" }, 400);
  try {
    const params = new URLSearchParams({ client_id: clientId });
    if (!start) {
      params.set("grant_type", "urn:ietf:params:oauth:grant-type:device_code");
      params.set("device_code", body.code);
    }
    const response = await fetch(
      start
        ? "https://github.com/login/device/code"
        : "https://github.com/login/oauth/access_token",
      {
        method: "POST",
        // workerd supports manual redirects. Reject all 3xx below via response.ok.
        redirect: "manual",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/x-www-form-urlencoded",
          "Cache-Control": "no-store",
          "User-Agent": "RepoHunter-Scanner",
        },
        body: params.toString(),
        signal: AbortSignal.timeout(12000),
      },
    );
    if (!response.ok) return unavailable();
    const data = await response.json();
    if (start) {
      if (
        data.verification_uri !== "https://github.com/login/device" ||
        !/^[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(data.user_code) ||
        !codePattern.test(data.device_code) ||
        !Number.isInteger(data.interval) ||
        !Number.isInteger(data.expires_in) ||
        data.expires_in < 1
      )
        return unavailable();
      return reply({
        userCode: data.user_code,
        code: data.device_code,
        interval: Math.max(5, data.interval),
        expires: Math.min(900, data.expires_in),
      });
    }
    if (data.error === "authorization_pending") return reply({ pending: true });
    if (data.error === "slow_down")
      return reply({
        pending: true,
        slow: true,
        interval: Number.isInteger(data.interval) ? data.interval : 0,
      });
    if (data.error) return reply({ error: "declined" }, 403);
    if (
      !Number.isInteger(data.expires_in) ||
      data.expires_in < 1 ||
      typeof data.access_token !== "string" ||
      !data.access_token
    )
      return unavailable();
    return reply({ token: data.access_token });
  } catch {
    return unavailable();
  }
}
