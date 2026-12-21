"use strict";
// Deterministic, advisory improvement suggestions from direct static map evidence.
// Pure: no DOM, no network, no edits. Suggestions grant no editing authority.

const RECOMMEND_HUB_MIN_IMPORTERS = 5; // "Highly connected": imported directly by at least this many files.

function recommendImprovements(graph) {
  const nodes = graph && Array.isArray(graph.nodes) ? graph.nodes : [];
  const byId = new Map();
  for (const n of nodes) {
    if (n && typeof n.id === "string" && n.id && !byId.has(n.id))
      byId.set(n.id, n);
  }
  // Static demos without annotations: derive direct links from edges (mocks are not imports).
  const derived = new Map();
  // Keep direct counts untouched. Only suggest a test via two distinct
  // value imports, excluding mock overrides and circular dependencies.
  const values = new Map(),
    mocks = new Map();
  const kinds = new Set(["import", "require", "dynamic-import", "re-export"]);
  const edges = graph && Array.isArray(graph.edges) ? graph.edges : [];
  for (const e of edges) {
    if (!e || e.source === e.target) continue;
    if (!byId.has(e.source) || !byId.has(e.target)) continue;
    if (e.kind === "mock") {
      if (!mocks.has(e.target)) mocks.set(e.target, new Set());
      mocks.get(e.target).add(e.source);
      continue;
    }
    if (kinds.has(e.kind ?? "import") && !e.type_only) {
      if (!values.has(e.target)) values.set(e.target, new Set());
      values.get(e.target).add(e.source);
    }
    if (!derived.has(e.source))
      derived.set(e.source, { importers: new Set(), dependencies: new Set() });
    if (!derived.has(e.target))
      derived.set(e.target, { importers: new Set(), dependencies: new Set() });
    derived.get(e.source).dependencies.add(e.target);
    derived.get(e.target).importers.add(e.source);
  }
  const eligible = (from, to) =>
    !mocks.get(to)?.has(from) && !values.get(from)?.has(to);
  function indirectTest(target) {
    for (const via of [...(values.get(target) ?? [])].sort()) {
      if (
        !eligible(via, target) ||
        !byId.get(via).role ||
        byId.get(via).role === "tests"
      )
        continue;
      for (const test of [...(values.get(via) ?? [])].sort()) {
        if (
          test !== target &&
          byId.get(test).role === "tests" &&
          eligible(test, via) &&
          eligible(test, target) &&
          !values.get(target).has(test)
        )
          return [test, via, target].join(" → ");
      }
    }
    return null;
  }
  const list = (v) =>
    Array.isArray(v) ? v.filter((p) => typeof p === "string") : [];
  const names = (paths) =>
    paths.length <= 3
      ? paths.join(", ")
      : `${paths.slice(0, 3).join(", ")} and ${paths.length - 3} more`;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  const out = [];
  for (const [path, node] of byId) {
    const d =
      node.decisions && typeof node.decisions === "object"
        ? node.decisions
        : null;
    const fallback = derived.get(path);
    const importers = d
      ? list(d.importers)
      : fallback
        ? [...fallback.importers].sort()
        : [];
    const dependencies = d
      ? list(d.dependencies)
      : fallback
        ? [...fallback.dependencies].sort()
        : [];
    let rec = null;
    if (node.analysis === "parse-error") {
      rec = {
        kind: "parse-error",
        rank: 0,
        priority: 1,
        title: "File could not be read as code",
        impact:
          "Its links to other files are missing from the map, so the picture around it may be incomplete.",
        evidence: "The scanner reported a parse error for this file.",
        fix: "Check the file for a syntax problem or unsupported syntax.",
        check: "Rescan and confirm the file no longer shows a parse error.",
      };
    } else if (d && d.untested_hotspot === true) {
      rec = {
        kind: "untested-importers",
        rank: 1,
        priority: 1,
        title: "Check how this file is tested",
        impact:
          "Other files use this code. The map found no direct test import, so check for indirect coverage before adding tests.",
        evidence: `Imported directly by ${plural(importers.length, "file")} (${names(importers)}). No qualifying direct test import was observed.`,
        fix: "Trace one behavior through a caller. If existing tests miss it, propose a focused regression test.",
        check:
          "Name the test that exercises the behavior. Verify that it catches a deliberate failure in a disposable copy.",
      };
      const chain = indirectTest(path);
      if (chain) {
        rec.title = "Check a possible indirect test";
        rec.impact =
          chain +
          ". Check whether this test exercises the behavior. The map only shows imports.";
        rec.evidence +=
          " Possible indirect test: " +
          chain +
          ". Static imports cannot establish execution or coverage.";
        rec.fix =
          "If the test is outside your scope, stop and request permission. If authorized, inspect its assertions and mocks before adding another test.";
        rec.check =
          "Run the test only if permitted. Record the revision and behavior it checked, or mark execution unverified.";
      }
    } else if (d && d.imports_changed === true) {
      const changed = dependencies.filter((p) => {
        const dep = byId.get(p);
        return dep && (dep.git_status || "Clean") !== "Clean";
      });
      rec = {
        kind: "changed-dependencies",
        rank: 2,
        priority: 2,
        title: "Depends on files that have changed",
        impact:
          "Uncommitted changes in files it uses may change how this file behaves.",
        evidence: `Directly imports ${plural(changed.length, "changed file")}: ${names(changed)}.`,
        fix: "Review this file alongside the changed files it uses.",
        check:
          "Run the tests that cover this file after reviewing the changes.",
      };
    } else if (importers.length >= RECOMMEND_HUB_MIN_IMPORTERS) {
      rec = {
        kind: "highly-connected",
        rank: 3,
        priority: 3,
        title: "Many files depend on this one",
        impact:
          "Several files import this code. Check their expectations before changing its behavior.",
        evidence: `Imported directly by ${plural(importers.length, "file")} and imports ${plural(dependencies.length, "file")}.`,
        fix: "Identify the shared behavior and check its callers. Keep the implementation if the interface still meets their needs.",
        check:
          "Run relevant caller tests and record which imports or behaviors changed.",
      };
    }
    if (!rec) continue;
    out.push({ rec, path, importers: importers.length });
  }
  out.sort(
    (a, b) =>
      a.rec.priority - b.rec.priority ||
      a.rec.rank - b.rec.rank ||
      b.importers - a.importers ||
      (a.path < b.path ? -1 : a.path > b.path ? 1 : 0),
  );
  return out.map(({ rec, path }) => ({
    id: `${rec.kind}:${path}`,
    path,
    kind: rec.kind,
    title: rec.title,
    impact: rec.impact,
    evidence: rec.evidence,
    fix: rec.fix,
    check: rec.check,
    priority: rec.priority,
  }));
}

if (typeof module !== "undefined" && module.exports)
  module.exports = { recommendImprovements };
