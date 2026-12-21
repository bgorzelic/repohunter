const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(
  "repohunter_explorer/static/recommend.js",
  "utf8",
);

function load() {
  const c = vm.createContext({});
  vm.runInContext(source, c);
  // JSON round-trip strips cross-realm prototypes for deepEqual.
  return (g) => JSON.parse(JSON.stringify(c.recommendImprovements(g)));
}
const FIELDS = [
  "id",
  "path",
  "kind",
  "title",
  "impact",
  "evidence",
  "fix",
  "check",
  "priority",
];
const dec = (o) => ({
  importers: [],
  dependencies: [],
  direct_tests: [],
  mocking_tests: [],
  analysis_known: true,
  untested_hotspot: false,
  changed: false,
  imports_changed: false,
  ...o,
});
const hubImporters = ["a.ts", "b.ts", "c.ts", "d.ts", "e.ts"];
const graph = {
  nodes: [
    {
      id: "hub.ts",
      role: "engine",
      analysis: "typescript-ast",
      decisions: dec({ importers: hubImporters, direct_tests: ["t.test.ts"] }),
    },
    {
      id: "broken.py",
      role: "engine",
      analysis: "parse-error",
      decisions: dec({ analysis_known: false, untested_hotspot: null }),
    },
    {
      id: "core.ts",
      role: "engine",
      analysis: "typescript-ast",
      decisions: dec({
        importers: ["a.ts"],
        untested_hotspot: true,
        imports_changed: true,
      }),
    },
    {
      id: "uses.ts",
      role: "engine",
      analysis: "typescript-ast",
      decisions: dec({
        dependencies: ["dirty.ts", "hub.ts"],
        imports_changed: true,
      }),
    },
    {
      id: "dirty.ts",
      role: "engine",
      analysis: "typescript-ast",
      git_status: "Modified",
      decisions: dec({ changed: true }),
    },
    {
      id: "quiet.ts",
      role: "engine",
      analysis: "typescript-ast",
      decisions: dec({}),
    },
  ],
  edges: [],
};

test("one recommendation per relevant file, ordered by priority", () => {
  const recs = load()(graph);
  assert.deepEqual(
    recs.map((r) => [r.path, r.kind, r.priority]),
    [
      ["broken.py", "parse-error", 1],
      ["core.ts", "untested-importers", 1],
      ["uses.ts", "changed-dependencies", 2],
      ["hub.ts", "highly-connected", 3],
    ],
  );
  for (const r of recs) {
    assert.deepEqual(Object.keys(r), FIELDS);
    assert.equal(r.id, `${r.kind}:${r.path}`);
    for (const f of FIELDS.slice(0, -1))
      assert.ok(typeof r[f] === "string" && r[f].length > 0);
  }
  assert.equal(new Set(recs.map((r) => r.id)).size, recs.length);
  assert.match(recs[2].evidence, /1 changed file: dirty\.ts\./);
  assert.match(recs[3].evidence, /Imported directly by 5 files/);
});

test("deterministic regardless of input order and does not mutate input", () => {
  const before = JSON.stringify(graph);
  const rec = load();
  const a = rec(graph);
  const b = rec({ ...graph, nodes: [...graph.nodes].reverse() });
  assert.deepEqual(a, b);
  assert.equal(JSON.stringify(graph), before);
});

test("unknown analysis is not reported as untested; bad input is safe", () => {
  const rec = load();
  const g = {
    nodes: [
      {
        id: "x.ts",
        role: "engine",
        analysis: "structure-only",
        decisions: dec({
          importers: ["a.ts"],
          analysis_known: false,
          untested_hotspot: null,
        }),
      },
    ],
    edges: [],
  };
  assert.deepEqual(rec(g), []);
  assert.deepEqual(rec(null), []);
  assert.deepEqual(rec({}), []);
  assert.deepEqual(rec({ nodes: [null, { id: 3 }], edges: [null] }), []);
});

test("unannotated static demo graphs fall back to edges, ignoring mocks", () => {
  const nodes = ["h.ts", ...hubImporters, "m.test.ts"].map((id) => ({
    id,
    role: "engine",
    analysis: "typescript-ast",
  }));
  const edges = hubImporters
    .slice(0, 4)
    .map((s) => ({ source: s, target: "h.ts" }));
  edges.push({ source: "m.test.ts", target: "h.ts", kind: "mock" });
  assert.deepEqual(load()({ nodes, edges }), []);
  edges.push({ source: "e.ts", target: "h.ts" });
  assert.deepEqual(
    load()({ nodes, edges }).map((r) => r.id),
    ["highly-connected:h.ts"],
  );
});

function indirect(extra = [], first = {}, second = {}) {
  const edge = (source, target, overrides) => ({
    source,
    target,
    kind: "import",
    ...overrides,
  });
  const nodes = ["core", "caller", "spec", "other"].map((id) => ({
    id,
    role: id === "spec" ? "tests" : "engine",
    decisions: dec(
      id === "core" ? { untested_hotspot: true, importers: ["caller"] } : {},
    ),
  }));
  return {
    nodes,
    edges: [
      edge("spec", "caller", first),
      edge("caller", "core", second),
      ...extra,
    ],
  };
}

test("one deterministic two-hop lead preserves the direct evidence and scope", () => {
  const suggest = load();
  const g = indirect([{ source: "spec", target: "caller" }]);
  g.nodes.push({ id: "z", role: "tests" });
  g.edges.push({ source: "z", target: "caller", kind: "require" });
  const before = JSON.stringify(g);
  const [item] = suggest(g);
  assert.match(item.evidence, /spec → caller → core/);
  assert.match(item.fix, /outside your scope, stop and request permission/);
  assert.match(item.check, /only if permitted/);
  assert.match(item.evidence, /No qualifying direct test import/);
  assert.match(item.evidence, /cannot establish execution or coverage/);
  assert.equal(item.kind, "untested-importers");
  assert.equal(JSON.stringify(g), before);
  assert.deepEqual(
    suggest({ nodes: g.nodes.reverse(), edges: g.edges.reverse() }),
    [item],
  );
});

test("no lead for mocked, type-only, disconnected, self or cyclic links", () => {
  const suggest = load();
  const mock = (source, target) => ({ source, target, kind: "mock" });
  for (const g of [
    indirect([mock("spec", "core")]),
    indirect([mock("spec", "caller")]),
    indirect([mock("caller", "core")]),
    indirect([], { type_only: true }),
    indirect([], {}, { type_only: true }),
    indirect([], { source: "other" }),
    indirect([], { target: "spec" }),
    indirect([], { source: "core" }),
    indirect([{ source: "core", target: "caller" }]),
    indirect([{ source: "caller", target: "spec" }]),
    indirect([], { kind: "unknown" }),
    indirect([], {}, { source: "other" }),
  ])
    assert.doesNotMatch(suggest(g)[0].evidence, /→/);
});
