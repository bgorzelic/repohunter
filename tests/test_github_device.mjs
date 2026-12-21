import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const source = await readFile(
  new URL("../functions/api/github-device.js", import.meta.url),
  "utf8",
);
const { onRequest } = await import(
  "data:text/javascript;base64," + Buffer.from(source).toString("base64")
);
const base = "https://repohunter.dev";
const code = "x".repeat(40);
const start = { action: "start" },
  poll = { action: "poll", code };

async function send(body, extra = {}, suffix = "") {
  const text = JSON.stringify(body);
  const request = new Request(base + "/api/github-device" + suffix, {
    method: "POST",
    headers: {
      Origin: base,
      "Sec-Fetch-Site": "same-origin",
      "Content-Type": "application/json",
      "Content-Length": String(text.length),
      "X-RepoHunter": "connect",
      ...extra,
    },
    body: text,
  });
  const result = await onRequest({ request });
  assert.match(result.headers.get("cache-control"), /no-store/);
  assert.equal(result.headers.get("access-control-allow-origin"), null);
  return result.json();
}

test("device exchange only accepts same-origin sign-in fields", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch", async () => {
    throw Error();
  });
  for (const invalid of [
    { action: "start", repo: "fixture/example" },
    { action: "poll", code: "short" },
    null,
    { action: "read" },
    { ...poll, token: "fake" },
  ])
    assert.deepEqual(await send(invalid), { error: "invalid" });
  for (const override of [
    { Origin: "null" },
    { "Sec-Fetch-Site": "cross-site" },
    { "Content-Type": "text/plain" },
    { "X-RepoHunter": "no" },
    { "Content-Length": "220" },
  ])
    assert.deepEqual(await send(start, override), { error: "invalid" });
  assert.deepEqual(await send(start, {}, "?extra"), { error: "invalid" });
  assert.equal(fetch.mock.callCount(), 0);
});

test("device exchange restricts destinations and drops refresh credentials and upstream errors", async (t) => {
  let data = {
    user_code: "TEST-TEST",
    device_code: code,
    verification_uri: "https://github.com/login/device",
    expires_in: 999,
    interval: 1,
  };
  const fetch = t.mock.method(globalThis, "fetch", async () =>
    Response.json(data),
  );
  assert.deepEqual(await send(start), {
    userCode: "TEST-TEST",
    code,
    expires: 900,
    interval: 5,
  });
  data = { error: "authorization_pending" };
  assert.deepEqual(await send(poll), { pending: true });
  data = { error: "slow_down", interval: 11 };
  assert.deepEqual(await send(poll), {
    pending: true,
    slow: true,
    interval: 11,
  });
  data = { error: "access_denied", error_description: "private response" };
  assert.deepEqual(await send(poll), { error: "declined" });
  data = { access_token: "fixture", refresh_token: "discard" };
  assert.deepEqual(await send(poll), { error: "unavailable" });
  data.expires_in = 500;
  assert.deepEqual(await send(poll), { token: "fixture" });
  for (const [i, call] of fetch.mock.calls.entries()) {
    const [url, opts] = call.arguments;
    assert.equal(
      url,
      i
        ? "https://github.com/login/oauth/access_token"
        : "https://github.com/login/device/code",
    );
    assert.equal(opts.redirect, "manual");
    assert.equal(opts.method, "POST");
    assert.deepEqual(
      [...new URLSearchParams(opts.body).keys()],
      i ? ["client_id", "grant_type", "device_code"] : ["client_id"],
    );
  }
});

test("the Pages runtime never follows a sign-in redirect", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch", async (_url, options) => {
    // workerd rejects redirect mode "error" before sending the request.
    if (options.redirect !== "manual")
      throw new TypeError("unsupported redirect mode");
    return Response.redirect("https://example.invalid/", 302);
  });
  assert.deepEqual(await send(start), { error: "unavailable" });
  assert.equal(fetch.mock.callCount(), 1);
  assert.equal(fetch.mock.calls[0].arguments[1].redirect, "manual");
});
