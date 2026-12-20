const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");

test("authorship lens separates AI-marked, unmarked-after-markers, earlier history and no evidence", () => {
  const c = vm.createContext({ lens: "authorship", largeUntested: false, colors: {} });
  vm.runInContext(
    source.slice(source.indexOf("function lensStyle("), source.indexOf("function draw(")),
    c,
  );
  const a = (ai, human, unmarked) => ({ authorship: { ai, human, unmarked, bot: 0, unknown: 0 } });
  const label = (n) => c.lensStyle(n).label.split(" ·")[0];
  assert.equal(label({}), "No authorship evidence");
  assert.equal(label(a(0, 0, 0)), "No authorship evidence");
  assert.equal(label(a(0, 9, 0)), "No AI marker observed");
  assert.equal(label(a(0, 3, 6)), "Unmarked, not proven human");
  assert.equal(label(a(1, 5, 5)), "Some AI-marked");
  assert.equal(label(a(5, 3, 2)), "Mostly AI-marked");
});
