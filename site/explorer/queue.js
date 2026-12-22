"use strict";

// The queue is advisory. Only cyclePlan can turn a suggestion into a plan.
const queueCycle =
  typeof module !== "undefined" && module.exports
    ? require("./cycle.js")
    : { cyclePlan, cycleSignal };

function queuePath(path) {
  if (typeof path !== "string") return "";
  // Conservatively collide aliases even on checkouts that distinguish case.
  const key = path
    .normalize("NFKC")
    .replaceAll("\\", "/")
    .toUpperCase()
    .toLowerCase()
    .normalize("NFC");
  if (
    /[:\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u.test(
      key,
    ) ||
    key
      .split("/")
      .some(
        (part) =>
          !part ||
          part.startsWith("-") ||
          /[. ]$/.test(part) ||
          part === ".git",
      )
  )
    return "";
  return key;
}

function queueRevision(snapshot) {
  if (
    snapshot?.state !== "clean" ||
    typeof snapshot.head !== "string" ||
    !/^[a-f0-9]{40}$/.test(snapshot.head) ||
    ![snapshot.digest, snapshot.analyzer].every(
      (v) => typeof v === "string" && /^[a-f0-9]{64}$/.test(v),
    )
  )
    return "";
  return [snapshot.head, snapshot.digest, snapshot.analyzer].join("/");
}

function queueAccess(row) {
  const scope = row?.plan?.scope;
  const revision = queueRevision(scope?.snapshot);
  if (!revision)
    throw Error("Missing or stale revision. Rescan the clean checkout.");
  if (
    !Array.isArray(scope.allowed_paths) ||
    !Array.isArray(scope.read_only_paths) ||
    scope.selected !== row.issue?.path ||
    !scope.allowed_paths.includes(scope.selected)
  )
    throw Error("Invalid file scope. Rescan before scheduling.");
  const writes = scope.allowed_paths.map(queuePath);
  const reads = scope.read_only_paths.map(queuePath);
  const all = new Set([...writes, ...reads]);
  if (all.has("") || all.size !== reads.length + writes.length)
    throw Error(
      "Invalid or ambiguous path in scope. Rescan before scheduling.",
    );
  return { revision, writes, all };
}

function workQueue(map, issues, makePlan = queueCycle.cyclePlan) {
  const byId = new Map(map.nodes.map((n) => [n.id, n]));
  const files = [...byId.keys()].sort();
  const cache = { byId, files };
  const invalid =
    files.length !== map.nodes.length ||
    files.some((p) => !queuePath(p) || p.includes("\\"));
  const count = (issue) =>
    byId.get(issue.path)?.decisions?.importers?.length ?? 0;
  return [...issues]
    .sort(
      (a, b) =>
        (a.priority ?? 0) - (b.priority ?? 0) ||
        Number(b.kind === "parse-error") - Number(a.kind === "parse-error") ||
        count(b) - count(a) ||
        (a.path < b.path ? -1 : a.path > b.path ? 1 : 0),
    )
    .map((issue) => {
      try {
        if (invalid)
          throw Error("Invalid mapped path. Rescan before planning.");
        const plan = makePlan(map, issue, cache);
        const row = { issue, plan: { ...plan, files }, blocked: "" };
        const access = queueAccess(row);
        if (access.revision !== queueRevision(map.snapshot))
          throw Error("Stale scope. Rescan the clean checkout.");
        if (
          [...plan.scope.allowed_paths, ...plan.scope.read_only_paths].some(
            (p) => !byId.has(p),
          )
        )
          throw Error(
            "Scope includes an unmapped path. Rescan before planning.",
          );
        return row;
      } catch (error) {
        return {
          issue,
          plan: null,
          blocked:
            error instanceof TypeError
              ? "Incomplete scope. Rescan before planning."
              : error.message || "Plan unavailable.",
        };
      }
    });
}

function queueConflict(row, selectedRows) {
  if (row?.blocked) return row.blocked;
  try {
    const candidate = queueAccess(row);
    for (const other of selectedRows) {
      if (other.blocked) return other.blocked;
      const selected = queueAccess(other);
      if (candidate.revision !== selected.revision)
        return "Different snapshot revisions. Rescan before grouping tasks.";
      const overlap =
        candidate.writes.find((path) => selected.all.has(path)) ||
        selected.writes.find((path) => candidate.all.has(path));
      if (overlap)
        return (
          "Conflicts with " +
          other.issue.path +
          " on " +
          overlap +
          ". Schedule separately."
        );
    }
  } catch (error) {
    return error.message;
  }
  return "";
}

function proposeBatch(rows, limit = 4) {
  const selected = [];
  if (!Number.isSafeInteger(limit) || limit < 1) return selected;
  for (const row of rows) {
    if (!queueConflict(row, selected)) selected.push(row);
    if (selected.length === limit) break;
  }
  return selected;
}

function validReceipt(r) {
  const hash = (v) => typeof v === "string" && /^[a-f0-9]{64}$/.test(v);
  const commit = (v) => typeof v === "string" && /^[a-f0-9]{40}$/.test(v);
  const path = (p) => queuePath(p) && !p.includes("\\");
  const metrics = (m) =>
    Number.isSafeInteger(m?.importers) &&
    Number.isSafeInteger(m.direct_tests) &&
    m.direct_tests >= 0 &&
    m.importers >= m.direct_tests &&
    Object.keys(m).length === 2;
  if (
    r?.schema !== "repohunter.review-receipt.v1" ||
    Object.keys(r).length !== 19 || // v1 exports exactly the fields checked here.
    r.ruleset !== "repohunter.cycle.v1" ||
    r.example !== false ||
    r.executed_by_repohunter !== false ||
    !commit(r.head) ||
    !commit(r.base) ||
    r.head === r.base ||
    !hash(r.plan_sha256) ||
    !hash(r.analyzer) ||
    !path(r.selected) ||
    !metrics(r.before) ||
    !metrics(r.after) ||
    !Number.isSafeInteger(r.changed_count) ||
    r.changed_count < 1 ||
    !["inspect", "untested-importers", "highly-connected"].includes(r.kind) ||
    (r.kind === "untested-importers" &&
      (!r.before.importers || r.before.direct_tests)) ||
    (r.kind === "highly-connected" && r.before.importers < 5) ||
    !Array.isArray(r.lost_tests) ||
    !Array.isArray(r.added_tests) ||
    typeof r.recorded_at !== "string" ||
    !Number.isFinite(Date.parse(r.recorded_at)) ||
    new Date(r.recorded_at).toISOString() !== r.recorded_at ||
    r.signal !== queueCycle.cycleSignal(r)
  )
    return false;
  const paths = [r.selected, ...r.lost_tests, ...r.added_tests];
  if (
    !paths.every(path) ||
    new Set(paths.map(queuePath)).size !== paths.length ||
    r.lost_tests.length > r.before.direct_tests ||
    r.after.direct_tests !==
      r.before.direct_tests - r.lost_tests.length + r.added_tests.length
  )
    return false;
  return r.reviewer_result === "unknown"
    ? r.reference === null
    : ["passed", "failed"].includes(r.reviewer_result) &&
        typeof r.reference === "string" &&
        r.reference.trim().length > 0 &&
        r.reference.length <= 140 &&
        !/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/.test(
          r.reference,
        );
}

// v1 has no repository ID or ancestry proof. A matching path alone never
// establishes the result on the current checkout, or that any tests ran.
function receiptHistory(map, receipts) {
  if (!Array.isArray(receipts))
    throw Error("Expected a list of review receipts.");
  const nodes = new Map(map.nodes.map((n) => [n.id, n.decisions]));
  const seen = new Set();
  return receipts
    .map((receipt) => {
      if (receipt?.example === true)
        throw Error("Example receipts cannot be used as private evidence.");
      if (!validReceipt(receipt))
        throw Error("Invalid review receipt. Choose a private v1 receipt.");
      const key = [
        receipt.plan_sha256,
        receipt.head,
        queuePath(receipt.selected),
      ].join("/");
      if (seen.has(key))
        throw Error("Duplicate receipt for the same file, plan and revision.");
      seen.add(key);
      const d = nodes.get(receipt.selected);
      let status = "unrelated";
      if (d && receipt.head !== map.snapshot?.head) status = "historical";
      else if (
        d?.analysis_known &&
        queueRevision(map.snapshot) &&
        receipt.analyzer === map.snapshot.analyzer &&
        d.importers?.length === receipt.after.importers &&
        d.direct_tests?.length === receipt.after.direct_tests &&
        receipt.added_tests.every((p) => d.direct_tests.includes(p)) &&
        receipt.lost_tests.every((p) => !d.direct_tests.includes(p))
      )
        status = "current";
      return { receipt, status };
    })
    .sort(
      (a, b) =>
        Date.parse(b.receipt.recorded_at) - Date.parse(a.receipt.recorded_at),
    );
}

if (typeof module !== "undefined" && module.exports)
  module.exports = { workQueue, proposeBatch, queueConflict, receiptHistory };
