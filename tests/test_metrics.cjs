const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const diligenceMetrics = vm.runInNewContext(
  fs.readFileSync("repohunter_explorer/static/metrics.js", "utf8") +
    ";diligenceMetrics",
);

const EXPECTED_KEYS = [
  "files",
  "analyzed",
  "connections",
  "declarations",
  "hubs",
  "cycles",
  "reviewGaps",
];

const deepFreeze = (value) => {
  if (!value || typeof value !== "object") return value;
  Object.freeze(value);
  for (const v of Object.values(value)) deepFreeze(v);
  return value;
};

const run = (graph) => {
  const result = diligenceMetrics(graph);
  assert.deepEqual(Object.keys(result), EXPECTED_KEYS);
  return structuredClone(result);
};

test("handles missing, null, and malformed graph inputs", () => {
  const empty = {
    files: 0,
    analyzed: 0,
    connections: 0,
    declarations: 0,
    hubs: [],
    cycles: [],
    reviewGaps: [],
  };
  assert.deepEqual(run(undefined), empty);
  assert.deepEqual(run(null), empty);
  assert.deepEqual(run({}), empty);
  assert.deepEqual(
    run({
      nodes: [null, "bad", {}, { id: "" }, { id: 123 }],
      edges: [
        null,
        "bad",
        { source: "", target: "a", kind: "import", line: 1 },
      ],
    }),
    empty,
  );
});

test("handles pathological IDs, null bytes, and duplicate nodes without prototype bugs", () => {
  const graph = {
    nodes: [
      {
        id: "__proto__",
        role: "engine",
        analysis: "python-ast",
        lines: 150,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "__proto__",
        role: "engine",
        analysis: "python-ast",
        lines: 150,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "constructor",
        role: "interface",
        analysis: "typescript-ast",
        lines: 120,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      { id: "toString", role: "tools", analysis: "structure-only", lines: 200 },
      { id: "a\0b", role: "engine", analysis: "python-ast", lines: 10 },
      { id: "c", role: "engine", analysis: "python-ast", lines: 10 },
      { id: "a", role: "engine", analysis: "python-ast", lines: 10 },
      { id: "b\0c", role: "engine", analysis: "python-ast", lines: 10 },
    ],
    edges: [
      { source: "__proto__", target: "constructor", kind: "import", line: 1 },
      { source: "constructor", target: "__proto__", kind: "import", line: 2 },
      { source: "toString", target: "missing", kind: "import", line: 3 },
      { source: "a\0b", target: "c", kind: "import", line: 4 },
      { source: "a", target: "b\0c", kind: "import", line: 5 },
    ],
  };

  const result = run(graph);
  assert.equal(result.files, 7);
  assert.equal(result.analyzed, 6);
  assert.equal(result.connections, 4);
  assert.equal(result.declarations, 4);
  assert.deepEqual(result.cycles, [["__proto__", "constructor"]]);
  assert.deepEqual(result.reviewGaps, ["__proto__", "constructor"]);
  assert.deepEqual(result.hubs, [
    { path: "__proto__", importers: 1 },
    { path: "b\0c", importers: 1 },
    { path: "c", importers: 1 },
    { path: "constructor", importers: 1 },
  ]);
});

test("excludes mocks, self-loops, and dangling edges while counting duplicate declarations", () => {
  const graph = {
    nodes: [
      { id: "a.py", role: "engine", analysis: "python-ast", lines: 50 },
      { id: "b.py", role: "engine", analysis: "python-ast", lines: 50 },
      { id: "c.py", role: "engine", analysis: "parse-error", lines: 50 },
    ],
    edges: [
      { source: "a.py", target: "b.py", kind: "import", line: 1 },
      { source: "a.py", target: "b.py", kind: "import", line: 2 },
      { source: "a.py", target: "b.py", kind: "reexport", line: 3 },
      { source: "b.py", target: "a.py", kind: "mock", line: 4 },
      { source: "a.py", target: "a.py", kind: "import", line: 5 },
      { source: "a.py", target: "ghost.py", kind: "import", line: 6 },
      { source: "ghost.py", target: "b.py", kind: "import", line: 7 },
      { source: "c.py", target: "b.py", kind: "import", line: 8 },
    ],
  };

  const result = run(graph);
  assert.equal(result.files, 3);
  assert.equal(result.analyzed, 2);
  assert.equal(result.connections, 2);
  assert.equal(result.declarations, 4);
  assert.deepEqual(result.cycles, []);
  assert.deepEqual(result.hubs, [{ path: "b.py", importers: 2 }]);
});

test("ranks top 5 nonzero hubs with deterministic UTF-16 code unit tie-breaks", () => {
  const names = [
    "src1",
    "src2",
    "src3",
    "a.py",
    "B.py",
    "z.py",
    "m.py",
    "c.py",
    "d.py",
    "unused.py",
  ];
  const nodes = names.map((id) => ({
    id,
    role: "engine",
    analysis: "python-ast",
    lines: 10,
  }));
  const edges = [
    { source: "src1", target: "z.py", kind: "import", line: 1 },
    { source: "src2", target: "z.py", kind: "import", line: 2 },
    { source: "src3", target: "z.py", kind: "import", line: 3 },
    { source: "src1", target: "a.py", kind: "import", line: 4 },
    { source: "src2", target: "a.py", kind: "import", line: 5 },
    { source: "src1", target: "B.py", kind: "import", line: 6 },
    { source: "src2", target: "B.py", kind: "import", line: 7 },
    { source: "src1", target: "m.py", kind: "import", line: 8 },
    { source: "src1", target: "c.py", kind: "import", line: 9 },
    { source: "src1", target: "d.py", kind: "import", line: 10 },
  ];

  assert.deepEqual(run({ nodes, edges }).hubs, [
    { path: "z.py", importers: 3 },
    { path: "B.py", importers: 2 },
    { path: "a.py", importers: 2 },
    { path: "c.py", importers: 1 },
    { path: "d.py", importers: 1 },
  ]);
});

test("finds strongly connected groups size > 1 sorted deterministically", () => {
  const ids = ["x", "y", "z", "p", "q", "r", "solo", "sink"];
  const nodes = ids.map((id) => ({
    id,
    role: "engine",
    analysis: "python-ast",
    lines: 10,
  }));
  const edges = [
    // Overlapping figure-8 SCC: {x, y, z}
    { source: "x", target: "y", kind: "import", line: 1 },
    { source: "y", target: "x", kind: "import", line: 2 },
    { source: "y", target: "z", kind: "import", line: 3 },
    { source: "z", target: "y", kind: "import", line: 4 },
    // Bridge to separate SCC: {p, q, r}
    { source: "z", target: "p", kind: "import", line: 5 },
    { source: "p", target: "q", kind: "import", line: 6 },
    { source: "q", target: "r", kind: "import", line: 7 },
    { source: "r", target: "p", kind: "import", line: 8 },
    // Outgoing edge to sink + self-loop
    { source: "r", target: "sink", kind: "import", line: 9 },
    { source: "solo", target: "solo", kind: "import", line: 10 },
    { source: "sink", target: "solo", kind: "mock", line: 11 },
  ];

  assert.deepEqual(run({ nodes, edges }).cycles, [
    ["p", "q", "r"],
    ["x", "y", "z"],
  ]);
});

test("applies strict reviewGaps criteria and preserves frozen input", () => {
  const graph = deepFreeze({
    nodes: [
      {
        id: "Z.py",
        role: "engine",
        analysis: "python-ast",
        lines: 101,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "a.ts",
        role: "interface",
        analysis: "typescript-ast",
        lines: 250,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "tool.py",
        role: "tools",
        analysis: "python-ast",
        lines: 101,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "exact100.py",
        role: "engine",
        analysis: "python-ast",
        lines: 100,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "tests_role.py",
        role: "tests",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "docs_role.py",
        role: "docs",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "struct.py",
        role: "engine",
        analysis: "structure-only",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "untracked.py",
        role: "engine",
        analysis: "untracked-metadata",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "parse_err.py",
        role: "engine",
        analysis: "parse-error",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "unknown.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: false, direct_tests: [] },
      },
      {
        id: "truthy.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: "true", direct_tests: [] },
      },
      {
        id: "missing_tests.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: true },
      },
      {
        id: "null_tests.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: null },
      },
      {
        id: "tested.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
        decisions: { analysis_known: true, direct_tests: ["t.py"] },
      },
      {
        id: "no_decisions.py",
        role: "engine",
        analysis: "python-ast",
        lines: 300,
      },
      {
        id: "nan_lines.py",
        role: "engine",
        analysis: "python-ast",
        lines: Number.NaN,
        decisions: { analysis_known: true, direct_tests: [] },
      },
      {
        id: "str_lines.py",
        role: "engine",
        analysis: "python-ast",
        lines: "200",
        decisions: { analysis_known: true, direct_tests: [] },
      },
    ],
    edges: [],
  });

  const before = JSON.stringify(graph);
  const result = run(graph);
  assert.deepEqual(result.reviewGaps, ["Z.py", "a.ts", "tool.py"]);
  assert.equal(JSON.stringify(graph), before);
});

test("scales without recursion on a 4000-node chain and 4000-node cycle", () => {
  const n = 4000;
  const nodes = [];
  const edges = [];
  for (let i = 0; i < n; i += 1) {
    nodes.push({
      id: "n" + String(i).padStart(4, "0"),
      role: "engine",
      analysis: "python-ast",
      lines: 10,
    });
    if (i < n - 1) {
      edges.push({
        source: "n" + String(i).padStart(4, "0"),
        target: "n" + String(i + 1).padStart(4, "0"),
        kind: "import",
        line: i + 1,
      });
    }
  }

  const chainResult = run({ nodes, edges });
  assert.equal(chainResult.files, n);
  assert.equal(chainResult.analyzed, n);
  assert.equal(chainResult.connections, n - 1);
  assert.equal(chainResult.declarations, n - 1);
  assert.deepEqual(chainResult.cycles, []);

  edges.push({ source: "n3999", target: "n0000", kind: "import", line: n });
  const cycleResult = run({ nodes, edges });
  assert.equal(cycleResult.connections, n);
  assert.equal(cycleResult.cycles.length, 1);
  assert.equal(cycleResult.cycles[0].length, n);
  assert.equal(cycleResult.cycles[0][0], "n0000");
  assert.equal(cycleResult.cycles[0][n - 1], "n3999");
});
