const { test } = require("node:test");
const assert = require("node:assert/strict");
const {
  workQueue,
  queueConflict,
  proposeBatch,
  receiptHistory,
} = require("../repohunter_explorer/static/queue.js");
const {
  cyclePlan,
  cycleSignal,
} = require("../repohunter_explorer/static/cycle.js");
const snapshot = {
  state: "clean",
  head: "a".repeat(40),
  digest: "b".repeat(64),
  analyzer: "c".repeat(64),
  observed_at: "2026-12-22T06:30:00.000Z",
};
const issues = ["b.py", "c.py", "a.py", "d.py", "e.py", "f.py", "g.py"].map(
  (path) => ({
    path,
    kind: "inspect",
    priority: path === "c.py" ? 1 : 2,
  }),
);
const map = {
  snapshot,
  scope: { parse_errors: 0, script_structure_only: 0 },
  excluded: [],
  unresolved_imports: [],
  nodes: [
    ...issues.map((i) => ({
      id: i.path,
      decisions: {
        analysis_known: true,
        importers: ["caller.py"],
        direct_tests: [],
      },
    })),
    { id: "caller.py" },
  ],
  agent_scopes: Object.fromEntries(
    issues.map(({ path }) => [
      path,
      {
        snapshot,
        schema: "repohunter.agent-scope.v1",
        selected: path,
        allowed_paths: [path],
        read_only_paths: ["caller.py"],
        evidence_hashes: {
          [path]: snapshot.digest,
          "caller.py": snapshot.digest,
        },
      },
    ]),
  ),
};
const rows = workQueue(map, issues);
test("queue preserves the pinned cycle, file list shared, priority and ties deterministic", () => {
  assert.deepEqual(
    rows.map((r) => r.issue.path),
    ["c.py", "a.py", "b.py", "d.py", "e.py", "f.py", "g.py"],
  );
  assert.deepEqual(workQueue(map, [...issues].reverse()), rows);
  for (const row of rows) {
    assert.equal(row.blocked, "");
    assert.deepEqual(row.plan, cyclePlan(map, row.issue));
    assert.equal(row.plan.files, rows[0].plan.files);
  }
  assert.deepEqual(proposeBatch(rows), rows.slice(0, 4));
  assert.deepEqual(proposeBatch(rows, 0), []);
});
test("incomplete, stale, unmapped or unsafe tasks stay visible without entering a batch", () => {
  const m = structuredClone(map);
  m.nodes[0].decisions.analysis_known = false;
  m.agent_scopes["a.py"].snapshot = { ...snapshot, digest: "d".repeat(64) };
  for (const [path, p] of [
    ["d.py", "missing.py"],
    ["e.py", "../test.py"],
  ]) {
    m.agent_scopes[path].read_only_paths.push(p);
    m.agent_scopes[path].evidence_hashes[p] = snapshot.digest;
  }
  const queue = workQueue(m, issues);
  assert.deepEqual(
    queue.filter((r) => r.blocked && !r.plan).map((r) => r.issue.path),
    ["a.py", "b.py", "d.py", "e.py"],
  );
  assert.deepEqual(
    proposeBatch(queue, 2).map((r) => r.issue.path),
    ["c.py", "f.py"],
  );
});
test("writes exclude overlapping reads or writes, including case, Unicode and separator aliases", () => {
  const [a, b] = structuredClone(rows);
  a.plan.scope.allowed_paths.push("Src/CAFÉ.py");
  b.plan.scope.read_only_paths.push("src\\cafe\u0301.py");
  for (const [one, two] of [
    [a, b],
    [b, a],
  ])
    assert.match(queueConflict(one, [two]), /conflict/i);
  b.plan.scope.allowed_paths.push(b.plan.scope.read_only_paths.pop());
  assert.match(queueConflict(a, [b]), /conflict/i);
  assert.deepEqual(proposeBatch([a, b, rows[2]]), [a, rows[2]]);
  assert.match(queueConflict(a, [a]), /conflict/i);
});
test("different snapshots and malformed scopes fail closed", () => {
  const bad = structuredClone(rows[0]);
  bad.plan.scope.snapshot.head = "e".repeat(40);
  assert.match(queueConflict(bad, [rows[1]]), /revision/i);
  for (const path of [
    null,
    "",
    "/tmp/test",
    "a//b",
    "C:\\test",
    "a/../b",
    "a\u0000b",
    "-oops",
    "CALLER.PY",
  ]) {
    bad.plan.scope.allowed_paths = [bad.issue.path, path];
    assert.ok(queueConflict(bad, []));
  }
});
const receipt = {
  schema: "repohunter.review-receipt.v1",
  example: false,
  selected: "a.py",
  base: "b".repeat(40),
  head: snapshot.head,
  plan_sha256: "d".repeat(64),
  changed_count: 1,
  kind: "inspect",
  ruleset: "repohunter.cycle.v1",
  analyzer: snapshot.analyzer,
  before: { importers: 1, direct_tests: 0 },
  after: { importers: 1, direct_tests: 0 },
  lost_tests: [],
  added_tests: [],
  reviewer_result: "unknown",
  reference: null,
  recorded_at: snapshot.observed_at,
  executed_by_repohunter: false,
};
receipt.signal = cycleSignal(receipt);
test("receipts sort newest first, distinguish revisions and preserve reviewer attribution", () => {
  const older = {
    ...receipt,
    head: "e".repeat(40),
    recorded_at: "2026-12-21T06:30:00.000Z",
  };
  const other = {
    ...receipt,
    selected: "other.py",
    plan_sha256: "f".repeat(64),
    recorded_at: "2026-12-20T06:30:00.000Z",
  };
  const pass = { ...receipt, reviewer_result: "passed", reference: "test_a" };
  assert.deepEqual(receiptHistory(map, [older, other, pass]), [
    { receipt: pass, status: "current" },
    { receipt: older, status: "historical" },
    { receipt: other, status: "unrelated" },
  ]);
  for (const patch of [
    { analyzer: "a".repeat(64) },
    { after: { importers: 4, direct_tests: 0 } },
  ])
    assert.equal(
      receiptHistory(map, [{ ...receipt, ...patch }])[0].status,
      "unrelated",
    );
  assert.equal(
    receiptHistory({ ...map, snapshot: { ...snapshot, state: "modified" } }, [
      receipt,
    ])[0].status,
    "unrelated",
  );
});
test("reject examples, duplicates, malformed or inconsistent evidence and invented verification", () => {
  assert.throws(
    () => receiptHistory(map, [receipt, { ...receipt }]),
    /duplicate/i,
  );
  for (const patch of [
    { schema: null },
    { ruleset: "other" },
    { example: true },
    { example: undefined },
    { selected: "../x" },
    { head: receipt.base },
    { plan_sha256: "x" },
    { changed_count: 0 },
    { kind: "other" },
    { recorded_at: "2026-02-31T00:00:00.000Z" },
    { lost_tests: ["x"] },
    { added_tests: ["x"] },
    { before: { importers: 0, direct_tests: 1 } },
    { signal: "Verified" },
    { reviewer_result: "passed" },
    { reference: "no" },
    { reviewer_result: "failed", reference: "  " },
    { reviewer_result: "verified", reference: "x" },
    { executed_by_repohunter: true },
  ])
    assert.throws(() => receiptHistory(map, [{ ...receipt, ...patch }]));
});
test("distinct files can share a batch pin but extra receipt fields are rejected", () => {
  assert.equal(
    receiptHistory(map, [receipt, { ...receipt, selected: "b.py" }]).length,
    2,
  );
  assert.throws(() => receiptHistory(map, [{ ...receipt, verified: true }]));
});
test("classic scripts expose scheduling and receipt validation without a DOM", () => {
  const vm = require("node:vm");
  const context = vm.createContext({});
  for (const name of ["cycle", "queue"])
    vm.runInContext(
      require("node:fs").readFileSync(
        require.resolve("../repohunter_explorer/static/" + name + ".js"),
        "utf8",
      ),
      context,
    );
  assert.equal(context.proposeBatch(context.workQueue(map, issues)).length, 4);
  assert.equal(context.receiptHistory(map, [receipt])[0].status, "current");
});
