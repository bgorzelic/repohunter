const { test } = require("node:test");
const assert = require("node:assert/strict");
const {
  cyclePlan,
  cycleSignal,
} = require("../repohunter_explorer/static/cycle.js");
const snapshot = {
  head: "b".repeat(40),
  analyzer: "c".repeat(64),
  digest: "d".repeat(64),
  state: "clean",
  observed_at: "2026-01-01T00:00:00+00:00",
};
const scope = {
  schema: "repohunter.agent-scope.v1",
  snapshot,
  selected: "item.py",
  allowed_paths: ["item.py"],
  read_only_paths: ["use.py"],
  evidence_hashes: { "item.py": "a".repeat(64), "use.py": "b".repeat(64) },
};
const item = {
  id: "item.py",
  decisions: { analysis_known: true, importers: ["use.py"], direct_tests: [] },
};
const issue = { path: item.id, kind: "untested-importers" };
const g = {
  snapshot,
  scope: {
    parse_errors: 0,
    script_structure_only: 0,
    typescript_status: null,
    typescript_version: null,
  },
  nodes: [{ id: "use.py" }, item],
  excluded: [],
  unresolved_imports: [],
  agent_scopes: { "item.py": scope },
  private_note: "never include me",
};
test("cycle keeps the original scope and limits, independent of node order", () => {
  const p = cyclePlan(g, issue);
  assert.deepEqual(p.files, ["item.py", "use.py"]);
  assert.deepEqual(p.before, { importers: 1, direct_tests: 0 });
  assert.deepEqual(p.scope, scope);
  assert.doesNotMatch(JSON.stringify(p), /never include me/);
  assert.deepEqual(
    cyclePlan({ ...g, nodes: [...g.nodes].reverse() }, issue),
    p,
  );
});
test("dirty, stale, incomplete or widened scopes cannot become a baseline", () => {
  for (const bad of [
    { snapshot: { ...snapshot, state: "modified" } },
    { snapshot: { ...snapshot, digest: "a".repeat(64) } },
    { scope: { ...g.scope, parse_errors: 1 } },
    { scope: { ...g.scope, script_structure_only: 2 } },
    {
      agent_scopes: {
        "item.py": { ...scope, allowed_paths: ["item.py", "use.py"] },
      },
    },
    { agent_scopes: { "item.py": { ...scope, evidence_hashes: {} } } },
    { unresolved_imports: null },
  ])
    assert.throws(() => cyclePlan({ ...g, ...bad }, issue));
});
test("evaluate the original rule and surface test losses before interpreting counts", () => {
  const r = {
    kind: issue.kind,
    after: { importers: 1, direct_tests: 0 },
    lost_tests: [],
  };
  assert.match(cycleSignal(r), /still observed/i);
  assert.match(
    cycleSignal({ ...r, after: { importers: 0, direct_tests: 0 } }),
    /review/i,
  );
  assert.match(
    cycleSignal({ ...r, kind: "highly-connected", lost_tests: ["test.py"] }),
    /lost/i,
  );
  assert.match(cycleSignal({ ...r, kind: "inspect" }), /manual/i);
});
