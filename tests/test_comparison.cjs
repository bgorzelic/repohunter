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

const shared = vm.runInNewContext(
  source.slice(source.indexOf("const COMPARE_MAX_BYTES"), source.indexOf("let comparisonId")) +
    "\nsharedCode",
);
const sampled = (id, hash, hashes) => ({
  scope: { reuse: { method: "lines-v1" } },
  nodes: [{ id, sha256: hash.repeat(64), fingerprints: hashes.map((c) => c.repeat(64)) }],
});
test("match across paths, skip empty files and prioritize exact content", () => {
  const a = sampled("a.py", "a", ["a", "b", "c"]);
  const b = sampled("b.py", "a", ["a", "b", "c"]);
  const match = shared(a, b).matches.get("a.py");
  assert.equal(match.exact, true);
  assert.equal(match.path, "b.py");
  b.nodes[0].bytes = 0;
  assert.equal(shared(a, b).matches.size, 0);
});
test("partial match needs both opt-ins and three distinct windows", () => {
  const a = sampled("a.py", "a", ["a", "b", "c"]);
  const b = sampled("b.py", "b", ["a", "a", "b"]);
  assert.equal(shared(a, b).matches.size, 0);
  b.nodes[0].fingerprints.push("c".repeat(64));
  assert.equal(shared(a, b).matches.get("a.py").count, 3);
  delete a.scope.reuse;
  assert.equal(shared(a, b).matches.size, 0);
});
test("ignore common templates and reject invalid samples", () => {
  const a = sampled("a", "a", ["a", "b", "c"]);
  const b = sampled("b", "b", ["a", "b", "c"]);
  b.nodes = Array.from({ length: 17 }, (_, i) => ({ ...b.nodes[0], id: String(i) }));
  assert.equal(shared(a, b).matches.size, 0);
  b.nodes[0].fingerprints = ["not a hash"];
  assert.throws(() => shared(a, b), /Invalid fingerprints/);
});

const { recommendImprovements } = require("../repohunter_explorer/static/recommend.js");
const findingChanges = vm.runInNewContext(
  source.slice(source.indexOf("const COMPARE_MAX_BYTES"), source.indexOf("let comparisonId")) +
    "\nfindingChanges",
  { recommendImprovements },
);
const evidence = (tested) => ({
  repository: "sample",
  snapshot: { analyzer: "a", digest_version: 2 },
  nodes: [{
    id: "lib.py", sha256: "a".repeat(64), analysis: "python-ast",
    decisions: {
      analysis_known: true, untested_hotspot: !tested,
      importers: ["client.py"], direct_tests: tested ? ["test_lib.py"] : [],
    },
  }],
});

test("compare findings even when the selected file itself has identical bytes", () => {
  assert.equal(findingChanges(evidence(true), evidence(false))[0].state, "No longer flagged");
  assert.equal(findingChanges(evidence(false), evidence(true))[0].state, "New");
  assert.equal(findingChanges(evidence(false), evidence(false))[0].state, "Still flagged");
  assert.equal(findingChanges(evidence(true), evidence(true)).length, 0);
});

test("missing paths, hashes, analysis and mismatched sources are never fixes", () => {
  for (const mutate of [
    m => m.nodes.pop(),
    m => m.nodes[0].sha256 = null,
    m => delete m.nodes[0].decisions,
    m => m.nodes[0].decisions.analysis_known = false,
    m => m.snapshot.analyzer = "b",
    m => m.repository = "other",
  ]) {
    const current = evidence(true);
    mutate(current);
    assert.equal(findingChanges(current, evidence(false))[0].state, "Check manually");
  }
});
