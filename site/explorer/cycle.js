"use strict";

// A private plan is pinned independently of the editable assignment.
// Its only authority is the exact scope the reviewer approved.
function cyclePlan(map, issue, cache) {
  const scope = map.agent_scopes?.[issue.path],
    snapshot = map.snapshot;
  const decision = (
    cache
      ? cache.byId.get(issue.path)
      : map.nodes.find((n) => n.id === issue.path)
  )?.decisions;
  const info = map.scope;
  const digest = (x) => typeof x === "string" && /^[0-9a-f]{64}$/.test(x);
  if (
    snapshot.state !== "clean" ||
    !/^[0-9a-f]{40}$/.test(snapshot.head) ||
    !digest(snapshot.analyzer) ||
    !digest(snapshot.digest) ||
    !snapshot.observed_at ||
    scope?.snapshot?.head !== snapshot.head ||
    scope.snapshot.digest !== snapshot.digest ||
    scope.snapshot.state !== "clean" ||
    scope.snapshot.analyzer !== snapshot.analyzer
  )
    throw Error(
      "Start from a clean, committed snapshot. Rescan the checkout to refresh the scope.",
    );
  if (
    !decision?.analysis_known ||
    !["inspect", "untested-importers", "highly-connected"].includes(
      issue.kind,
    ) ||
    info?.parse_errors !== 0 ||
    info.script_structure_only !== 0 ||
    info.typescript_status ||
    !Array.isArray(map.excluded) ||
    !Array.isArray(map.unresolved_imports)
  )
    throw Error(
      "Analysis is incomplete. Check parser errors and TypeScript support, then rescan before planning.",
    );
  const allowed = new Set([issue.path, ...decision.direct_tests]);
  const evidence = [...scope.allowed_paths, ...scope.read_only_paths];
  if (
    scope.schema !== "repohunter.agent-scope.v1" ||
    scope.selected !== issue.path ||
    scope.allowed_paths.length !== allowed.size ||
    scope.allowed_paths.some((p) => !allowed.has(p)) ||
    new Set(evidence).size !== evidence.length ||
    !evidence.every((p) => digest(scope.evidence_hashes?.[p]))
  )
    throw Error(
      "Missing or inconsistent file evidence. Start with a new, complete local scan.",
    );
  return {
    schema: "repohunter.cycle.v1",
    scope,
    kind: issue.kind,
    typescript_version: info.typescript_version ?? null,
    before: {
      importers: decision.importers.length,
      direct_tests: decision.direct_tests.length,
    },
    files: cache?.files ?? map.nodes.map((n) => n.id).sort(),
    unresolved: map.unresolved_imports.length,
    excluded: map.excluded.length,
  };
}

function cycleSignal(result) {
  if (result.lost_tests.length)
    return "Direct test link lost · review required";
  if (result.kind === "inspect") return "Manual review";
  const { importers, direct_tests } = result.after;
  const persists =
    result.kind === "highly-connected"
      ? importers >= 5
      : importers > 0 && direct_tests === 0;
  return persists
    ? "Signal still observed"
    : "Signal changed · review required";
}

function initCycle(map, download, locate, demo) {
  const get = (id) => document.getElementById(id);
  const panel = get("cycle-plan"),
    save = get("cycle-save"),
    approve = get("cycle-approve");
  let generation = 0;
  function reset() {
    generation++;
    panel.open = false;
    approve.checked = false;
    save.disabled = true;
    get("cycle-next").hidden = true;
    get("cycle-command").textContent = "";
    get("cycle-status").textContent = "";
    get("cycle-form").hidden = true;
    save.onclick = null;
  }
  function select(issue) {
    reset();
    if (get("cycle-demo")) {
      get("cycle-status").textContent =
        "This is a public example. To approve your own scope, run repohunter diligence --repo . -o ../baseline.html in a clean checkout and open that local report.";
      return;
    }
    let plan;
    try {
      plan = cyclePlan(map, issue);
    } catch (e) {
      get("cycle-status").textContent = e.message;
      return;
    }
    const form = get("cycle-form");
    form.hidden = false;
    get("cycle-base").textContent = map.snapshot.head.slice(0, 10);
    get("cycle-limits").textContent =
      plan.files.length +
      " mapped · " +
      plan.excluded +
      " exclusions · " +
      plan.unresolved +
      " unresolved imports";
    const paths = get("cycle-paths");
    paths.replaceChildren();
    for (const path of plan.scope.allowed_paths) {
      const li = document.createElement("li");
      li.textContent = path;
      paths.append(li);
    }
    approve.onchange = () => {
      generation++;
      save.disabled = !approve.checked;
      get("cycle-next").hidden = true;
      get("cycle-command").textContent = "";
    };
    save.onclick = async () => {
      if (!approve.checked || save.disabled) return;
      const here = ++generation;
      save.disabled = true;
      const text = JSON.stringify(plan, null, 2) + "\n";
      try {
        const bytes = new TextEncoder().encode(text);
        if (bytes.length > 8 * 1024 * 1024) throw Error("Plan too large");
        const hash = await crypto.subtle.digest("SHA-256", bytes);
        if (here !== generation || !approve.checked) return;
        const pin = Array.from(new Uint8Array(hash), (b) =>
          b.toString(16).padStart(2, "0"),
        ).join("");
        download("cycle.json", text, "application/json");
        get("cycle-command").textContent =
          "repohunter recheck --repo . --plan ../repohunter-cycle.json --pin " +
          pin +
          " -o ../recheck.html";
        get("cycle-next").hidden = false;
        get("cycle-command").focus();
      } catch {
        if (here === generation)
          get("cycle-status").textContent =
            "Could not pin the plan. Use a current browser on localhost or offline and a plan under 8 MiB.";
      } finally {
        if (here === generation) save.disabled = !approve.checked;
      }
    };
  }

  const r = map.recheck;
  if (r) {
    const target = map.nodes.find((n) => n.id === r.selected);
    const metrics = ["importers", "direct_tests"];
    const valid =
      r.schema === "repohunter.recheck.v1" &&
      r.head === map.snapshot.head &&
      typeof r.base === "string" &&
      /^[0-9a-f]{40}$/.test(r.base) &&
      r.base !== r.head &&
      typeof r.pin === "string" &&
      /^[0-9a-f]{64}$/.test(r.pin) &&
      Number.isSafeInteger(r.changed_count) &&
      r.changed_count > 0 &&
      ["highly-connected", "untested-importers", "inspect"].includes(r.kind) &&
      Array.isArray(r.lost_tests) &&
      Array.isArray(r.added_tests) &&
      metrics.every(
        (k) =>
          Number.isSafeInteger(r.before?.[k]) &&
          r.before[k] >= 0 &&
          Number.isSafeInteger(r.after?.[k]) &&
          r.after[k] === target?.decisions?.[k]?.length,
      );
    const result = get("cycle-result");
    result.hidden = false;
    if (!valid) {
      result.textContent =
        "Unverified rescan. Repeat the check with the original plan and pin.";
      return select;
    }
    get("cycle-type").textContent = demo
      ? "Worked example · synthetic checkout"
      : "Private rescan · local evidence";
    if (demo) get("cycle-story").hidden = false;
    get("cycle-file").textContent = r.selected;
    get("cycle-revisions").textContent =
      r.base.slice(0, 10) + " → " + r.head.slice(0, 10);
    get("cycle-changed").textContent =
      r.changed_count +
      " changed " +
      (r.changed_count === 1 ? "file" : "files") +
      " within scope";
    get("cycle-signal").textContent = cycleSignal(r);
    for (const key of metrics)
      get("cycle-" + key).textContent = r.before[key] + " → " + r.after[key];
    get("cycle-note").textContent =
      r.lost_tests.length +
      " direct test links lost · " +
      r.added_tests.length +
      " added. Import links cannot establish test coverage.";
    get("cycle-map").onclick = () => locate(r.selected);
    get("cycle-record").textContent =
      "Baseline " + r.base + "\nRescan " + r.head + "\nPlan SHA-256 " + r.pin;
    const state = get("cycle-behavior"),
      ref = get("cycle-ref"),
      action = get("cycle-export");
    function update() {
      action.disabled = state.value !== "unknown" && !ref.value.trim();
      get("cycle-test").textContent =
        state.value === "unknown"
          ? "Tests unverified"
          : action.disabled
            ? "Test reference required"
            : state.value === "passed"
              ? "Pass reported by reviewer"
              : "Failure reported by reviewer";
    }
    state.onchange = ref.oninput = update;
    update();
    action.onclick = () => {
      update();
      if (action.disabled) return;
      const record = {
        schema: "repohunter.review-receipt.v1",
        example: demo,
        selected: r.selected,
        base: r.base,
        head: r.head,
        plan_sha256: r.pin,
        changed_count: r.changed_count,
        kind: r.kind,
        ruleset: "repohunter.cycle.v1",
        analyzer: map.snapshot.analyzer,
        before: r.before,
        after: r.after,
        lost_tests: r.lost_tests,
        added_tests: r.added_tests,
        signal: cycleSignal(r),
        reviewer_result: state.value,
        reference: state.value === "unknown" ? null : ref.value.trim(),
        recorded_at: new Date().toISOString(),
        executed_by_repohunter: false,
      };
      download(
        "review-receipt.json",
        JSON.stringify(record, null, 2) + "\n",
        "application/json",
      );
    };
  }
  return select;
}
if (typeof module !== "undefined") module.exports = { cyclePlan, cycleSignal };
