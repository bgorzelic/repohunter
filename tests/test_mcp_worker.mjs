// The hosted MCP endpoint, driven through its fetch handler with fake upstreams. No network.
import test from "node:test";
import assert from "node:assert/strict";
import { handle, slugOf } from "../worker/mcp/src/app.js";

const REPO = { full_name: "acme/widget", html_url: "https://github.com/acme/widget", stargazers_count: 5000,
  license: { spdx_id: "MIT" }, pushed_at: new Date().toISOString(), created_at: "2018-01-01T00:00:00Z" };
const calls = [];
const upstream = async (url, init) => {
  calls.push({ url: String(url), init });
  if (String(url) === "https://api.github.com/repos/acme/widget") return Response.json(REPO);
  if (String(url) === "https://api.github.com/repos/acme/limited")
    return new Response("{}", { status: 403, headers: { "x-ratelimit-remaining": "0" } });
  return new Response("{}", { status: 404 });
};
const HEADERS = { "content-type": "application/json", accept: "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18" };
const rpc = async (method, params, env = {}) => {
  const r = await handle(new Request("https://mcp.test/mcp", { method: "POST", headers: HEADERS,
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) }), env, upstream);
  return { status: r.status, type: r.headers.get("content-type"), body: await r.json(), cors: r.headers.get("access-control-allow-origin") };
};
const call = (name, args, env) => rpc("tools/call", { name, arguments: args }, env);

test("initialize answers as plain JSON with instructions", async () => {
  const r = await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "t", version: "1" } });
  assert.equal(r.status, 200);
  assert.match(r.type, /application\/json/);
  assert.equal(r.cors, "*");
  assert.equal(r.body.result.serverInfo.name, "repohunter");
  assert.match(r.body.result.instructions, /not a security audit/);
});

test("every tool is read-only, titled, described and has both schemas", async () => {
  const { body } = await rpc("tools/list", {});
  assert.deepEqual(body.result.tools.map((t) => t.name), ["check_repo", "compare_repos", "check_package"]);
  for (const t of body.result.tools) {
    assert.ok(t.title && t.description.startsWith("Use this"), t.name);
    assert.equal(t.inputSchema.type, "object");
    assert.equal(t.outputSchema.type, "object");
    assert.deepEqual(t.annotations, { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true });
  }
});

test("check_repo returns the verdict as structured content and accepts a link", async () => {
  const { body } = await call("check_repo", { repo: "https://github.com/acme/widget.git" });
  const out = body.result.structuredContent;
  assert.equal(out.verdict, "GO");
  assert.equal(out.repo, "acme/widget");
  assert.equal(out.report, "https://repohunter.dev/r/acme/widget");
  assert.deepEqual(JSON.parse(body.result.content[0].text), out);
  assert.ok(!body.result.isError);
});

test("a missing repo, a rate limit and junk are errors that say what happened, never a verdict", async () => {
  for (const [repo, words] of [["acme/nothing", /No public repository/], ["acme/limited", /rate limit/], ["not a repo", /owner\/name/]]) {
    const { body } = await call("check_repo", { repo });
    assert.equal(body.result.isError, true, repo);
    assert.match(body.result.content[0].text, words);
    assert.ok(!("verdict" in JSON.parse(body.result.content[0].text)));
  }
});

test("the GitHub token is sent to GitHub only and never comes back", async () => {
  calls.length = 0;
  const r = await call("check_repo", { repo: "acme/widget" }, { GITHUB_TOKEN: "s3cr3t-value" });
  assert.equal(calls[0].init.headers.Authorization, "Bearer s3cr3t-value");
  assert.ok(!JSON.stringify(r.body).includes("s3cr3t-value"));
  calls.length = 0;
  await call("check_package", { name: "left-pad" }, { GITHUB_TOKEN: "s3cr3t-value" });
  assert.ok(calls.length >= 2 && calls.every((c) => !JSON.stringify(c.init).includes("s3cr3t-value")));
});

test("compare_repos keeps the order and reports each one", async () => {
  const { body } = await call("compare_repos", { repos: ["acme/nothing", "acme/widget"] });
  assert.deepEqual(body.result.structuredContent.repos.map((r) => r.found), [false, true]);
  const one = await call("compare_repos", { repos: ["acme/widget"] });
  assert.ok(one.body.result.isError || one.body.error, "one repo is not a comparison");
});

test("check_package flags an invented near-copy name on the registry it names", async () => {
  const { body } = await call("check_package", { name: "reqeusts", registry: "pypi" });
  const [r] = body.result.structuredContent.results;
  assert.equal(r.verdict, "SKIP");
  assert.equal(r.exists, false);
  assert.equal(r.lookalike.of, "requests");
  const both = await call("check_package", { name: "zzz-not-a-thing" });
  assert.deepEqual(both.body.result.structuredContent.results.map((x) => x.ecosystem), ["pypi", "npm"]);
});

test("only POST /mcp is served; other routes answer plainly", async () => {
  const get = (path, env = {}, method = "GET") => handle(new Request("https://mcp.test" + path, { method }), env, upstream);
  assert.equal((await get("/mcp")).status, 405);
  assert.equal((await get("/mcp", {}, "DELETE")).status, 405);
  assert.equal((await get("/mcp", {}, "OPTIONS")).status, 204);
  assert.equal((await get("/health")).status, 200);
  assert.equal((await get("/")).status, 404);
  assert.equal((await get("/.well-known/openai-apps-challenge")).status, 404);
  const proof = await get("/.well-known/openai-apps-challenge", { OPENAI_APPS_CHALLENGE: "tok-123" });
  assert.equal(await proof.text(), "tok-123");
  assert.match(proof.headers.get("content-type"), /text\/plain/);
  const big = await handle(new Request("https://mcp.test/mcp", { method: "POST", headers: { ...HEADERS, "content-length": "999999" }, body: "{}" }), {}, upstream);
  assert.equal(big.status, 413);
});

test("slugOf takes owner/name or a GitHub link and nothing else", () => {
  assert.equal(slugOf("fastapi/fastapi"), "fastapi/fastapi");
  assert.equal(slugOf("https://github.com/pallets/flask/tree/main/src?x=1"), "pallets/flask");
  for (const bad of ["", "flask", "a/..", "https://evil.example/a/b", "a b/c", "-a/b"]) assert.equal(slugOf(bad), null, bad);
});
