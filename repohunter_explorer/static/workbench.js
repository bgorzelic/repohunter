"use strict";

// The browser plans a batch. Only a local, explicit CLI invocation prepares it.
function initWorkbench(map, issues, locate, download, demo, choices) {
  const get = (id) => document.getElementById("work-" + id);
  const panel = document.getElementById("workbench");
  const opener = get("open");
  opener.disabled = false;
  const hosted = !!document.getElementById("cycle-demo");
  if (hosted && !demo) {
    opener.onclick = () => location.assign("./?workbench=demo");
    opener.title = "Open the synthetic workbench demo";
    return;
  }
  const agents = ["Claude", "Gemini", "ChatGPT", "Viktor", "Codex", "Human"];
  const deferred = new Set();
  let rows,
    selected = [],
    owners = new Map(),
    generation = 0,
    history = [];
  const make = (tag, text) => {
    const e = document.createElement(tag);
    e.textContent = text;
    return e;
  };
  const action = (text, handler) => {
    const e = make("button", text);
    e.type = "button";
    e.onclick = handler;
    return e;
  };
  const label = (element, name) => element.setAttribute("aria-label", name);
  const id = (row) => row.issue.path;
  const held = (row) =>
    deferred.has(row) || choices.get(id(row)) === "Deferred";
  function invalidate() {
    generation++;
    get("approve").checked = false;
    get("save").disabled = true;
    get("next").hidden = true;
    get("commands").textContent = "";
    get("message").textContent = "";
  }
  function showQueue(focus) {
    const list = get("list"),
      filter = get("filter").value.toLowerCase().trim();
    list.replaceChildren();
    let target,
      shown = 0;
    for (const row of rows) {
      const issue = row.issue,
        path = id(row);
      if (!(path + " " + issue.title).toLowerCase().includes(filter)) continue;
      if (++shown > 100) {
        list.append(
          make("p", "Showing 100 matches. Filter by path to narrow the list."),
        );
        break;
      }
      const active = selected.includes(row),
        deferredHere = held(row);
      const reason = active ? "" : queueConflict(row, selected);
      const card = make("article", "");
      const state = active
        ? "Queued"
        : deferredHere
          ? "Deferred"
          : reason
            ? "Blocked"
            : selected.length >= 4
              ? "Batch full"
              : "Available";
      card.dataset.state = state;
      const status = make("small", state + " · " + issue.title);
      const title = make("strong", path);
      const detail = make("p", reason || issue.evidence);
      card.append(status, title, detail);
      const controls = make("div", "");
      const toggle = action(active ? "Remove" : "Queue", () => {
        if (active) selected = selected.filter((r) => r !== row);
        else selected.push(row);
        refresh(row);
      });
      label(toggle, toggle.textContent + " " + path);
      toggle.disabled =
        !active && (deferredHere || !!reason || selected.length >= 4);
      const show = action("Show on map", () => locate(path));
      label(show, "Show " + path + " on map");
      controls.append(toggle, show);
      if (choices.get(path) !== "Deferred") {
        const defer = action(deferredHere ? "Restore" : "Defer", () => {
          if (deferred.has(row)) deferred.delete(row);
          else deferred.add(row);
          selected = selected.filter((r) => r !== row);
          refresh(row);
        });
        label(defer, defer.textContent + " " + path);
        controls.append(defer);
        if (row === focus) target = toggle.disabled ? defer : toggle;
      } else card.append(make("p", "Restore this finding in Improvements."));
      card.append(controls);
      list.append(card);
    }
    if (!shown)
      list.append(
        make(
          "p",
          rows.length
            ? "No matching files."
            : "No ranked findings. Check scan limits before drawing conclusions.",
        ),
      );
    target?.focus();
  }
  function makeTask(row) {
    const agent = owners.get(row);
    const assignment = buildAssignment(map, row.issue, "build", row.issue.fix);
    return { agent, plan: row.plan, assignment };
  }
  function refresh(focus) {
    invalidate();
    const tasks = get("tasks");
    tasks.replaceChildren();
    let ready = selected.length > 0;
    get("summary").textContent =
      selected.length + " of 4 slots filled · " + rows.length + " findings";
    for (const [i, row] of selected.entries()) {
      if (!owners.has(row))
        owners.set(
          row,
          agents.find((a) => !selected.some((r) => owners.get(r) === a)) ||
            "Human",
        );
      const card = make("article", "");
      const choose = make("select", "");
      label(choose, "Assign " + id(row));
      agents.forEach((a) =>
        choose.add(new Option(a, a, false, a === owners.get(row))),
      );
      choose.onchange = () => {
        owners.set(row, choose.value);
        invalidate();
      };
      card.append(
        make("strong", i + 1 + ". " + id(row)),
        choose,
        make("p", "May edit · " + row.plan.scope.allowed_paths.join(", ")),
      );
      const preview = make("details", "");
      preview.append(make("summary", "Read assignment and limits"));
      try {
        preview.append(make("pre", makeTask(row).assignment));
      } catch {
        ready = false;
        preview.append(
          make("p", "Assignment unavailable. Remove this file and rescan."),
        );
        preview.open = true;
      }
      card.append(preview);
      tasks.append(card);
    }
    get("approve").disabled = !ready;
    showQueue(focus);
  }
  function suggest() {
    selected = proposeBatch(rows.filter((r) => !held(r)));
    get("filter").value = "";
    refresh();
  }
  function open() {
    if (!rows) {
      rows = workQueue(map, issues);
      suggest();
    }
    panel.hidden = false;
    opener.setAttribute("aria-expanded", "true");
    if (!demo || document.activeElement === opener)
      get("title").focus({ preventScroll: true });
    panel.scrollIntoView({ block: "start" });
  }
  opener.onclick = open;
  get("close").onclick = () => {
    panel.hidden = true;
    opener.setAttribute("aria-expanded", "false");
    // The opener sits in the header's More menu, which is closed by now.
    (opener.closest("details:not([open])")?.querySelector("summary") ?? opener).focus();
  };
  get("filter").oninput = () => showQueue();
  get("suggest").onclick = suggest;
  get("label").textContent =
    (demo ? "Interactive demo · sample checkout" : "Local plan · private") +
    " · " +
    map.snapshot.head.slice(0, 10);
  get("context").textContent =
    (demo
      ? "Try removing a queued task to unlock a conflicting one. This example uses synthetic files. "
      : "Review the suggested batch before preparing local branches. ") +
    map.nodes.length +
    " mapped · " +
    map.excluded.length +
    " excluded · " +
    map.unresolved_imports.length +
    " unresolved imports.";
  get("consent").textContent = demo
    ? "Preview these sample handoffs. Nothing runs or leaves this page."
    : "I approve these paths and assignments for local preparation. The private batch includes mapped paths and hashes.";
  if (demo) {
    get("save").textContent = "Preview handoff";
    get("input").hidden = true;
    get("privacy").textContent =
      "Open a private local report to review your receipts. This public demo does not import review receipts.";
  }
  get("approve").onchange = () => {
    if (!get("approve").checked) invalidate();
    else get("save").disabled = false;
  };
  get("save").onclick = async () => {
    if (!get("approve").checked || get("save").disabled || !selected.length)
      return;
    const current = ++generation;
    get("save").disabled = true;
    try {
      if (demo) {
        get("instructions").textContent =
          "Example only. Start your own queue with RepoHunter 0.13.0 in a clean local checkout. Open baseline.html, choose Back to map, then Workbench.";
        get("commands").textContent =
          selected
            .map(
              (r, i) =>
                "task-" + (i + 1) + " · " + owners.get(r) + " → " + id(r),
            )
            .join("\n") +
          "\n\nrepohunter diligence --repo . -o ../baseline.html";
      } else {
        const body =
          JSON.stringify(
            { schema: "repohunter.batch.v1", tasks: selected.map(makeTask) },
            null,
            2,
          ) + "\n";
        const bytes = new TextEncoder().encode(body);
        if (bytes.length > 8 * 1024 * 1024) throw Error();
        const digest = await crypto.subtle.digest("SHA-256", bytes);
        if (current !== generation) return;
        const pin = Array.from(new Uint8Array(digest), (b) =>
          b.toString(16).padStart(2, "0"),
        ).join("");
        download("batch.json", body, "application/json");
        const cmd =
          "repohunter workbench --repo . --batch ../repohunter-batch.json --pin " +
          pin +
          " --out ../workbench";
        get("instructions").textContent =
          "Keep repohunter-batch.json one folder above the original checkout. Save these commands separately. Run the first once to create branches. Review task-N/assignment.md before giving an agent access to its task-N/checkout. The second command watches commits and writes offline reports. For one-time approvals on macOS or Linux, use the last command instead. Omit --agents and its path for tests only. Stop with Ctrl+C.";
        get("commands").textContent =
          cmd +
          " --prepare\n\n" +
          cmd +
          " --watch\n\n" +
          cmd +
          " --control --agents ../agents.json";
      }
      get("next").hidden = false;
      get("step").focus();
    } catch {
      if (current === generation)
        get("message").textContent =
          "Could not save. Use a modern browser offline or on localhost and keep the batch under 8 MiB.";
    } finally {
      if (current === generation) get("save").disabled = false;
    }
  };
  get("files").onchange = async (event) => {
    const input = event.target,
      files = Array.from(input.files);
    input.value = "";
    if (!files.length || demo) return;
    input.disabled = true;
    try {
      if (
        history.length + files.length > 100 ||
        files.some((f) => f.size > 65536)
      )
        throw Error();
      const receipts = await Promise.all(
        files.map(async (f) => JSON.parse(await f.text())),
      );
      const next = receiptHistory(map, history.concat(receipts));
      const cards = [];
      for (const { receipt: r, status } of next) {
        const card = make("article", "");
        card.append(
          make("strong", r.selected + " · " + r.kind),
          make(
            "small",
            status + " · " + r.head.slice(0, 10) + " · " + r.recorded_at,
          ),
        );
        card.append(
          make(
            "p",
            r.signal +
              " · Reviewer result: " +
              r.reviewer_result +
              (r.reference ? " · " + r.reference : ""),
          ),
        );
        card.append(
          make(
            "p",
            status === "current"
              ? r.reviewer_result === "passed" &&
                !r.lost_tests.length &&
                r.signal.startsWith("Signal changed")
                ? "Review the change and confirm the test evidence."
                : "Follow-up needed. Inspect the finding and test evidence."
              : "Prior or unmatched evidence. Recheck this revision before relying on it.",
          ),
        );
        const detail = make("details", "");
        detail.append(
          make("summary", "Review evidence"),
          make("pre", JSON.stringify(r, null, 2)),
        );
        card.append(detail);
        cards.push(card);
      }
      history = next.map((x) => x.receipt);
      get("records").replaceChildren(...cards);
      get("count").textContent = history.length + " loaded";
      get("error").textContent = "";
    } catch {
      get("error").textContent =
        "No receipts added. Use unique, valid private review receipts only, up to 100 files of 64 KiB each.";
    } finally {
      input.disabled = false;
    }
  };
  if (demo || location.hash === "#workbench") open();
  return () => {
    if (rows) {
      selected = selected.filter((r) => !held(r));
      refresh();
    }
  };
}
