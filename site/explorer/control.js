"use strict";

(() => {
  // Consume the capability before the asynchronous map load. Keep it in this closure.
  const demo = new URLSearchParams(location.search).get("workbench") === "demo";
  const local = location.hostname === "127.0.0.1";
  const token =
    local && /^#control=[a-f0-9]{64}$/.test(location.hash)
      ? location.hash.slice(9)
      : null;
  if (token)
    history.replaceState(
      history.state,
      "",
      location.pathname + location.search,
    );

  async function post(payload) {
    const response = await fetch("/control", {
      method: "POST",
      mode: "same-origin",
      redirect: "error",
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "same-origin",
      headers: { "Content-Type": "application/json", "X-RepoHunter": token },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (result.error) throw new Error(result.error);
    if (!response.ok)
      throw new Error("Request declined. Check the local workbench.");
    return result;
  }

  // Independent examples from the storefront fixture. No request or real executable.
  function simulation() {
    const agents = ["Claude", "Codex"];
    const tasks = ["checkout.py", "shipping.py"].map((file, i) => ({
      id: "task-" + (i + 1),
      file,
      agent: agents[i],
      branch: "sample/task-" + (i + 1),
      head: "cf858e8af907139531ee0124a93f06b55e161029",
      status: "ready",
      run: i ? { agent: agents[i], status: "failed", exit_code: 1 } : null,
    }));
    let ticket;
    return async ({ action, task, agent }) => {
      if (action === "state") return { tasks, agents };
      const row = tasks.find((t) => t.id === task);
      if (action === "preview") {
        ticket = { row, agent };
        return {
          ...row,
          agent,
          ticket: "sample",
          argv: ["sample-runner", agent, row.file],
          assignment:
            "Review " +
            row.file +
            " for missing test coverage. Limit changes to the approved scope. Explain any remaining gaps.",
        };
      }
      if (action === "cancel") {
        row.run.status = "cancelled";
        row.status = "ready";
      } else {
        const { row, agent } = ticket;
        const run = (row.run = {
          id: "sample",
          agent,
          status: "running",
          head: row.head,
        });
        row.status = "running";
        setTimeout(() => {
          if (row.run !== run || run.status !== "running") return;
          row.status = "ready";
          run.status = agent === "Tests" ? "passed" : "completed";
          if (agent === "Tests")
            Object.assign(run, { tests: 3, skipped: 0, self_reported: true });
        }, 4000);
      }
      return { ok: true };
    };
  }

  function element(tag, text = "", className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function button(text, handler, className) {
    const node = element("button", text, className);
    node.type = "button";
    node.onclick = handler;
    return node;
  }
  function update(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }

  window.initControl = function (locate) {
    if (demo && !document.getElementById("cycle-demo")) return;
    if ((!demo && !token) || document.getElementById("control")) return;
    const workbench = document.getElementById("workbench");
    const request = demo ? simulation() : post;
    const panel = element("section");
    panel.id = "control";
    panel.setAttribute("aria-labelledby", "control-title");
    const title = element("h2", demo ? "Run simulation" : "Local runs");
    title.id = "control-title";
    title.tabIndex = -1;
    const summary = element("span", "Checking tasks…");
    summary.setAttribute("role", "status");
    const header = element("div", "", "control-bar");
    header.append(title, summary);
    const message = element("div", "", "control-message");
    message.setAttribute("role", "alert");
    panel.append(
      header,
      element(
        "p",
        demo
          ? "Simulation only · Two fixed examples, separate from your queue. No commands run or data is sent."
          : "Approve each run separately. Tests require a clean, in-scope commit with changes. The map shows the baseline.",
      ),
      message,
    );
    if (demo) {
      workbench.after(panel);
      document.getElementById("work-close").before(
        button("Try a simulated run", () => {
          title.focus();
          panel.scrollIntoView({ block: "start" });
        }),
      );
    } else {
      workbench.before(panel);
      document.querySelector(".masthead .local").textContent =
        "Local · approval required";
      const open = button("Local runs", () => {
        title.focus();
        panel.scrollIntoView({ block: "start" });
      });
      document.getElementById("work-open").before(open);
      title.focus();
    }

    const dialog = element("dialog");
    dialog.id = "control-dialog";
    dialog.setAttribute("aria-labelledby", "control-heading");
    document.body.append(dialog);
    const cards = new Map();
    let reviewing = false;
    let generation = 0,
      timer;

    function review(preview, origin) {
      const heading = element(
        "h2",
        (demo ? "Simulate " : "Review ") + preview.agent + " · " + preview.file,
      );
      heading.id = "control-heading";
      heading.tabIndex = -1;
      const args = element("pre", JSON.stringify(preview.argv, null, 2));
      const assignment = element(
        "pre",
        preview.assignment || "No assignment sent to the test runner.",
      );
      args.tabIndex = assignment.tabIndex = 0;
      const back = button("Go back", () => dialog.close());
      back.id = "control-back";
      const approve = button(demo ? "Simulate run" : "Approve and run", () => {
        approve.disabled = true;
        dialog.close();
        act({ action: "launch", ticket: preview.ticket }, origin);
      });
      approve.id = "control-approve";
      const actions = element("div", "", "control-bar");
      actions.append(back, approve);
      dialog.replaceChildren(
        heading,
        element("code", "Branch · " + preview.branch),
        element("code", "Revision · " + preview.head),
        ...(preview.checkout
          ? [element("code", "Checkout · " + preview.checkout)]
          : []),
        element("h3", "Exact arguments (argv)"),
        args,
        element("h3", "Assignment"),
        assignment,
        element(
          "p",
          demo
            ? "Simulation only. No program runs and no data is sent."
            : "Agents and tests run with your user privileges, including file and network access. Tests execute repository code. Run only code you trust. Agents may send code to a provider and incur charges. Detached processes may survive cancellation or timeout.",
        ),
        actions,
      );
      dialog.showModal();
      heading.focus();
      dialog.scrollTop = 0;
    }

    function makeCard(task, agents) {
      const card = element("article");
      card.dataset.task = task.id;
      const map = button(task.file, () => locate(task.file), "control-map");
      map.setAttribute("aria-label", "Show " + task.file + " on baseline map");
      const detail = element("div");
      const branch = element("code");
      const status = element("div", "", "control-status");
      status.setAttribute("role", "status");
      const help = element("div", "", "control-advice");
      const evidence = element("details");
      const proof = element("pre");
      evidence.append(element("summary", "Run evidence"), proof);
      detail.append(map, branch, status, help, evidence);
      const select = element("select");
      select.setAttribute("aria-label", "Choose runner for " + task.file);
      for (const a of [...agents, "Tests"]) select.add(new Option(a, a));
      if (agents.includes(task.agent)) select.value = task.agent;
      const preview = button(
        "Review run",
        () =>
          act(
            { action: "preview", task: task.id, agent: select.value },
            preview,
          ),
        "control-preview",
      );
      const cancel = button("Cancel run", null, "control-cancel");
      const controls = element("div", "", "control-bar");
      controls.append(select, preview, cancel);
      card.append(detail, controls);
      panel.append(card);
      return ({ run, head, branch: name, status: state }) => {
        const running = run?.status === "running";
        const result = run?.status || state;
        // The result comes from the process that ran the repo's own code, which could forge it.
        // A forged pass looks the same as an honest one, so no such pass is shown as verified.
        const reported = result === "passed" && run?.self_reported;
        card.dataset.state = state === "ready" ? result : state;
        update(
          branch,
          task.id +
            " · " +
            name +
            " · " +
            head.slice(0, 10) +
            " · Assigned to " +
            task.agent,
        );
        const parts = run
          ? [run.agent, reported ? "reported passed" : result.replace("_", " ")]
          : [state];
        if (run && state !== "ready" && state !== result) parts.push(state);
        if (run?.agent === "Tests" && !running && run.tests != null)
          parts.push(
            run.tests + (run.tests === 1 ? " test" : " tests"),
            run.skipped + " skipped",
          );
        if (run?.missing) parts.push(run.missing + " listed but not reported");
        if (run?.self_reported && !running)
          parts.push("self-reported by the repo's test process");
        if (run?.exit_code != null) parts.push("exit " + run.exit_code);
        update(status, parts.join(" · "));
        update(
          help,
          state === "stale" || result === "stale"
            ? "Revision changed. Recheck the task before continuing."
            : state === "blocked"
              ? "Check the task checkout and scope before continuing."
              : result === "no_tests"
                ? "No tests were found or run. Add tests before relying on this check."
                : result === "invalid"
                  ? "The run left no usable result record. Do not rely on it."
                  : ["failed", "incomplete", "timeout", "error"].includes(result)
                    ? "Inspect the result or choose another agent. No automatic retry."
                    : result === "completed"
                      ? "Agent finished. Review the diff and run tests separately."
                      : reported
                        ? "The repo's own code reported this pass and could fake it. Review the diff before relying on it."
                        : "",
        );
        evidence.hidden = !run?.head || running;
        if (run && !running) {
          const { head, digest, before, after, truncated, expected_failures } =
            run;
          update(
            proof,
            JSON.stringify(
              {
                id: run.id,
                head,
                digest,
                truncated,
                before,
                after,
                expected_failures,
                self_reported: run.self_reported,
              },
              null,
              2,
            ),
          );
        }
        select.disabled = preview.disabled = state !== "ready" || running;
        preview.hidden = select.hidden = running;
        cancel.hidden = !running;
        cancel.disabled = false;
        cancel.onclick = () =>
          act({ action: "cancel", task: task.id, run: run.id }, cancel);
      };
    }

    async function poll() {
      const current = ++generation;
      try {
        const { tasks, agents } = await request({ action: "state" });
        if (current !== generation) return;
        for (const task of tasks) {
          if (!cards.has(task.id)) cards.set(task.id, makeCard(task, agents));
          cards.get(task.id)(task);
        }
        const running = tasks.filter((t) => t.status === "running").length;
        update(summary, tasks.length + " tasks · " + running + " running");
      } catch {
        if (current !== generation) return;
        update(summary, "Status unavailable · Checking again…");
        panel
          .querySelectorAll(".control-status")
          .forEach((n) => update(n, "Status unavailable"));
        panel
          .querySelectorAll("select, .control-preview")
          .forEach((n) => (n.disabled = true));
      }
      if (current === generation) timer = setTimeout(poll, demo ? 500 : 2000);
    }

    async function act(payload, origin) {
      const previewing = payload.action === "preview";
      if (previewing) {
        if (reviewing || dialog.open) return;
        reviewing = true;
      }
      // Do not allow an older poll to overwrite a newer action.
      clearTimeout(timer);
      ++generation;
      origin.disabled = true;
      message.textContent = "";
      try {
        const response = await request(payload);
        if (previewing) {
          origin.disabled = false;
          origin.focus();
          review(response, origin);
        }
      } catch (error) {
        message.textContent =
          error.message + " Check task status before trying again.";
      } finally {
        if (previewing) reviewing = false;
        poll();
      }
    }
    poll();
  };
})();
