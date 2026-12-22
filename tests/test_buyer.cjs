const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = ["metrics", "buyer"]
  .map((name) =>
    fs.readFileSync("repohunter_explorer/static/" + name + ".js", "utf8"),
  )
  .join("\n");
const facts = vm.runInNewContext(source + "\nbuyerFacts");
const secret = "PRIVATE</style><img src=x>";
const sample = {
  repository: secret,
  brief: { by: secret, for: secret },
  agent_scopes: [secret],
  snapshot: {
    state: "modified",
    head: secret,
    observed_at: "2022-12-21T12:00:00+00:00",
    scanner_version: "0.9.2",
  },
  excluded: [secret],
  unresolved_imports: [secret],
  scope: { omitted_source_types: {} },
  nodes: [
    {
      id: secret,
      role: "engine",
      analysis: "python-ast",
      lines: 120,
      decisions: { analysis_known: true, direct_tests: [] },
    },
  ],
  edges: [],
};
test("only fixed categories, normalized dates and aggregate ranges leave the map", () => {
  const f = facts(sample);
  assert.doesNotMatch(JSON.stringify(f), /PRIVATE|<img/);
  assert.equal(f.observed, "2022-12-21");
  assert.equal(f.version, "0.9.2");
  assert.match(f.state, /uncommitted/);
  assert.equal(f.tests, "Under 5");
  assert.equal(f.size, "Under 5");
  assert.match(f.limits, /excluded/);
  assert.match(f.limits, /unresolved/i);
});
test("legacy or incomplete evidence never becomes zero findings", () => {
  for (const g of [
    {},
    {
      ...sample,
      nodes: [
        { id: secret, analysis: "python-ast", role: "engine", lines: 120 },
      ],
      edges: null,
      snapshot: { observed_at: secret, scanner_version: secret, state: secret },
    },
  ]) {
    const f = facts(g);
    assert.equal(f.tests, "Unknown");
    assert.equal(f.cycles, "Unknown");
    assert.equal(f.observed, "Unknown");
    assert.equal(f.version, "Unknown");
    assert.doesNotMatch(JSON.stringify(f), /PRIVATE/);
  }
});
