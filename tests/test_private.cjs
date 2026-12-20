const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function lookup(fetch) {
  return vm.runInNewContext(
    fs.readFileSync("site/lookup.js", "utf8") + "\nfetchMetadata",
    { fetch, AbortController, setTimeout, clearTimeout },
  );
}
test("credentials stay on one direct metadata request", async () => {
  let count = 0;
  const load = lookup(async (url, init) => {
    count++;
    assert.equal(url, "https://api.github.com/repos/example/project");
    assert.equal(init.headers.Authorization, "Bearer fixture-only");
    assert.equal(init.redirect, "error");
    assert.equal(init.credentials, "omit");
    assert.equal(init.referrerPolicy, "no-referrer");
    assert.equal(init.cache, "no-store");
    return {
      ok: true,
      status: 200,
      json: async () => ({ full_name: "example/Project", private: true }),
    };
  });
  assert.equal((await load("example/project", "fixture-only")).private, true);
  assert.equal(count, 1);
});
test("invalid routes never reach GitHub and mismatched responses are rejected", async () => {
  let count = 0;
  const load = lookup(async () => {
    count++;
    return {
      ok: true,
      json: async () => ({ full_name: "wrong/project", private: true }),
    };
  });
  for (const slug of [
    "foo/..",
    "x/y/z",
    "owner/name?x=1",
    "//example.org",
    "x/.",
    "a/a%2fb",
  ])
    await assert.rejects(load(slug, "fixture-only"), /owner\/name/);
  assert.equal(count, 0);
  await assert.rejects(load("example/project", "fixture-only"), /confirm/);
});
test("API errors do not echo request credentials or response bodies", async () => {
  for (const status of [401, 403, 404, 429, 500]) {
    const load = lookup(async () => ({
      status,
      ok: false,
      headers: { get: () => null },
      json: async () => {
        throw new Error("fixture-only");
      },
    }));
    await assert.rejects(
      load("example/project", "fixture-only"),
      (e) => !e.message.includes("fixture-only"),
    );
  }
});
