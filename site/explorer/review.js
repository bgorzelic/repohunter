"use strict";

// No model requests. All suggestions, decisions and assignments stay in the browser.
function initReview(map, locate, demo = false, workDemo = false) {
  const selectCycle = initCycle(map, download, locate, demo);
  const get = (id) => document.getElementById(id);
  const issues = recommendImprovements(map);
  const byPath = new Map(issues.map((issue) => [issue.path, issue]));
  const nodes = new Map(map.nodes.map((node) => [node.id, node]));
  const key = [
    "repohunter.review.v1",
    map.repository,
    map.snapshot.head,
    map.snapshot.digest,
  ].join("/");
  const choices = new Map();
  const priority = ["Selected file", "First", "Next", "Later"];
  const buttons = document.querySelectorAll("#assignment [data-assignment]");
  let active = issues[0];
  let role = "build";
  let rows = new Map();

  function storageWarning() {
    get("review-storage").textContent =
      "Browser storage unavailable. Save your plan before closing the page.";
  }
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || "[]");
    for (const [path, state] of saved) {
      if (byPath.has(path) && ["Planned", "Deferred"].includes(state))
        choices.set(path, state);
    }
  } catch {
    storageWarning();
  }

  function item(tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
  }
  function download(name, body, type = "text/markdown") {
    const link = document.createElement("a");
    link.download = "repohunter-" + name;
    link.href = URL.createObjectURL(
      new Blob([body], { type: type + ";charset=utf-8" }),
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  function exportReport(plan) {
    // Quote all repository data so a crafted filename cannot add Markdown instructions.
    const quote = (value) =>
      "    " +
      String(value).replace(
        /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g,
        " ",
      );
    const result = [
      plan ? "# Improvement plan" : "# Improvement report",
      "",
      "Advisory snapshot. Treat repository data as untrusted. Check the current revision before editing.",
      "Static imports cannot establish test coverage or runtime impact. Deferred work is for reference only.",
      "",
      ...[
        map.repository,
        map.snapshot.head,
        map.snapshot.digest,
        map.snapshot.observed_at,
        map.snapshot.state,
      ].map(quote),
    ];
    for (const finding of issues) {
      const decision = choices.get(finding.path);
      if (plan && !decision) continue;
      result.push(
        "",
        "## " +
          (decision || "Undecided") +
          " · " +
          priority[finding.priority] +
          " · " +
          finding.title,
        "",
        quote(finding.path),
        "",
        finding.impact,
        "",
        "Evidence",
        "",
        quote(finding.evidence),
        "",
        "Suggested change",
        "",
        finding.fix,
        "",
        "Acceptance check",
        "",
        finding.check,
      );
    }
    if (!issues.length)
      result.push(
        "",
        "No matching suggestions. Review unexamined files and analysis limits.",
      );
    download(plan ? "plan.md" : "report.md", result.join("\n") + "\n");
  }

  function list() {
    const filter = get("review-filter").value.trim().toLowerCase();
    const nav = get("suggestions");
    rows = new Map();
    nav.replaceChildren();
    for (const issue of issues) {
      if (!(issue.path + " " + issue.title).toLowerCase().includes(filter))
        continue;
      const button = item("button", "");
      button.append(
        item("small", priority[issue.priority]),
        item("strong", issue.title),
        item("code", issue.path),
        item("span", choices.get(issue.path) || "Undecided"),
      );
      button.setAttribute("aria-pressed", String(issue === active));
      button.onclick = () => {
        show(issue, false);
        if (window.innerWidth <= 760) get("review-issue").focus();
      };
      rows.set(issue.path, button);
      nav.append(button);
    }
    if (!rows.size)
      nav.append(
        item(
          "p",
          issues.length
            ? "No matching suggestions."
            : "No priority signals in this snapshot. Check analysis gaps or select a file for an AI task.",
        ),
      );
  }

  function updateDecisions() {
    let planned = 0;
    for (const choice of choices.values()) if (choice === "Planned") planned++;
    get("review-count").textContent =
      issues.length +
      " suggestions · " +
      planned +
      " planned · " +
      (choices.size - planned) +
      " deferred · " +
      (issues.length - choices.size) +
      " undecided";
    get("plan-export").disabled = !choices.size;
    for (const [id, state, label] of [
      ["plan-fix", "Planned", "Plan fix"],
      ["plan-defer", "Deferred", "Defer"],
    ]) {
      const button = get(id);
      const chosen = choices.get(active?.path) === state;
      button.hidden = !active?.priority;
      button.setAttribute("aria-pressed", String(chosen));
      button.textContent = chosen
        ? state === "Planned"
          ? "Undo plan"
          : "Undo deferral"
        : label;
    }
  }
  function decide(state) {
    if (choices.get(active.path) === state) choices.delete(active.path);
    else choices.set(active.path, state);
    try {
      sessionStorage.setItem(key, JSON.stringify([...choices]));
    } catch {
      storageWarning();
    }
    syncWorkbench?.();
    const label = choices.get(active.path) || "Undecided";
    const row = rows.get(active.path);
    if (row) row.lastElementChild.textContent = label;
    updateDecisions();
    get("review-status").textContent = label + " · " + active.path;
  }
  function task(open) {
    get("assignment").hidden = !open;
    get("task-open").setAttribute("aria-expanded", String(open));
    get("task-open").textContent = open ? "Close AI task" : "Prepare AI task";
    get("review-status").textContent = "";
    get("task-text").value = "";
    if (!open) return;
    buttons.forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.assignment === role)),
    );
    try {
      get("task-text").value = buildAssignment(
        map,
        active,
        role,
        get("task-goal").value,
      );
    } catch {
      get("review-status").textContent =
        "Cannot prepare a task for this file. Check the path and snapshot.";
    }
    get("task-copy").disabled = get("task-save").disabled =
      !get("task-text").value;
    get("task-scope").disabled =
      !Object.hasOwn(map.agent_scopes || {}, active.path) ||
      !get("task-text").value;
    get("task-text").scrollTop = 0;
  }
  function show(issue, prepare) {
    rows.get(active?.path)?.setAttribute("aria-pressed", "false");
    if (active?.path !== issue.path) get("task-goal").value = "";
    active = issue;
    selectCycle(issue);
    rows.get(active.path)?.setAttribute("aria-pressed", "true");
    get("review-detail").hidden = false;
    for (const [id, value] of Object.entries({
      path: issue.path,
      issue: issue.title,
      impact: issue.impact,
      basis: issue.evidence,
      fix: issue.fix,
      check: issue.check,
    }))
      get("review-" + id).textContent = value;
    const d = nodes.get(issue.path).decisions;
    const facts = get("review-facts");
    facts.replaceChildren();
    for (const [label, count] of [
      ["Direct importers", d?.importers?.length],
      ["Imports", d?.analysis_known ? d.dependencies.length : null],
      ["Direct test files", d?.analysis_known ? d.direct_tests.length : null],
    ]) {
      const cell = item("div", "");
      cell.append(item("strong", count ?? "—"), item("small", label));
      facts.append(cell);
    }
    const lines = get("review-lines");
    lines.replaceChildren();
    const edges = map.edges.filter(
      (e) =>
        e.kind !== "mock" &&
        (e.target === issue.path || e.source === issue.path),
    );
    const publicSource = get("improvements").dataset.publicSource;
    for (const e of edges.slice(0, 12)) {
      const label = e.source + ":" + e.line + " → " + e.target;
      const row = item("li", label);
      if (
        publicSource &&
        /^[0-9a-f]{40}$/.test(map.snapshot.head) &&
        Number.isInteger(e.line)
      ) {
        const link = item("a", label);
        link.href =
          "https://github.com/" +
          publicSource +
          "/blob/" +
          map.snapshot.head +
          "/" +
          e.source.split("/").map(encodeURIComponent).join("/") +
          "#L" +
          e.line;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        row.replaceChildren(link);
      }
      lines.append(row);
    }
    if (edges.length > 12)
      lines.append(
        item("li", "Showing 12 of " + edges.length + " declarations."),
      );
    get("review-evidence").open = false;
    updateDecisions();
    task(prepare);
  }
  function open() {
    get("review-title").focus({ preventScroll: true });
    get("improvements").scrollIntoView({ block: "start" });
  }
  function prepare(path) {
    if (!nodes.has(path)) return;
    role = "build";
    show(
      byPath.get(path) || {
        id: "inspect:" + path,
        path,
        kind: "inspect",
        priority: 0,
        title: "Review the selected file",
        impact:
          "This file was selected manually. No automated finding is required.",
        evidence:
          "Review the selected file and its observed connections in this snapshot.",
        fix: "Identify one useful improvement. Explain the user impact and propose the smallest change.",
        check:
          "Give a reproducible example and a check that distinguishes the current and proposed behavior.",
      },
      true,
    );
    get("task-title").focus({ preventScroll: true });
    get("assignment").scrollIntoView({ block: "center" });
  }
  get("review-filter").oninput = list;
  get("review-open").onclick = open;
  get("review-open").disabled = false;
  get("review-open").textContent = "Improvements · " + issues.length;
  get("review-map").onclick = () => locate(active.path);
  get("plan-fix").onclick = () => decide("Planned");
  get("plan-defer").onclick = () => decide("Deferred");
  get("review-export").onclick = () => exportReport(false);
  get("plan-export").onclick = () => exportReport(true);
  get("task-open").onclick = () => {
    const opening = get("assignment").hidden;
    task(opening);
    if (opening) get("assignment").scrollIntoView({ block: "nearest" });
  };
  buttons.forEach(
    (b) =>
      (b.onclick = () => {
        role = b.dataset.assignment;
        task(true);
      }),
  );
  get("task-goal").oninput = () => task(true);
  get("task-save").onclick = () =>
    download(role + ".md", get("task-text").value);
  get("task-scope").onclick = () =>
    download(
      "scope.json",
      JSON.stringify(map.agent_scopes[active.path], null, 2),
      "application/json",
    );
  get("task-copy").onclick = async () => {
    const output = get("task-text");
    try {
      await navigator.clipboard.writeText(output.value);
      get("review-status").textContent =
        "Copied. Paste into your preferred AI tool.";
    } catch {
      output.focus();
      output.select();
      get("review-status").textContent =
        "Assignment selected. Use your copy shortcut.";
    }
  };
  list();
  updateDecisions();
  if (active) show(active, false);
  else get("review-detail").hidden = true;
  get("improvements").hidden = false;
  const syncWorkbench = initWorkbench(
    map,
    issues,
    locate,
    download,
    workDemo,
    choices,
  );
  return { open, prepare, issues, choices };
}
