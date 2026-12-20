const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");
const compare = vm.runInNewContext(
  source.slice(source.indexOf("const COMPARE_MAX_BYTES"), source.indexOf("let comparisonId")) +
    "\ncompareSnapshots",
);
const map = (entries) => ({
  nodes: entries.map(([id, hash]) => ({ id, sha256: hash && hash.repeat(64) })),
});

test("metadata-only transitions never count as additions or removals", () => {
  const before = map([["a", null], ["b", "b"], ["c", "c"], ["old", "d"]]);
  const after = map([["a", "a"], ["b", null], ["c", "f"], ["new", "a"]]);
  const result = compare(after, before);
  assert.deepEqual([...result.added], ["new"]);
  assert.deepEqual([...result.removed], ["old"]);
  assert.deepEqual([...result.changed], ["c"]);
  assert.equal(result.unhashedBefore, 1);
  assert.equal(result.unhashedNow, 1);
});
test("reject ambiguous and malformed evidence", () => {
  for (const rows of [[["a", null], ["a", "a"]], [["a", "g"]], [["", "b"]]]) {
    assert.throws(() => compare(map([]), map(rows)));
  }
});
