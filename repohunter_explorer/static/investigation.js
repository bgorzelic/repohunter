"use strict";

function renderActivity(el, events, live) {
  const states = new Map();
  for (const event of events) states.set(event.reviewer, event.state);
  const title = live ? "Live review" : "Recorded review";
  el.className = "review-activity";
  el.setAttribute("aria-label", title);
  el.setAttribute("aria-live", live ? "polite" : "off");
  const label = document.createElement("strong");
  label.textContent = title;
  const items = document.createElement("ul");
  for (const [name, state] of states) {
    const li = document.createElement("li");
    li.textContent = name + " · " + state;
    li.dataset.state = state;
    items.append(li);
  }
  el.replaceChildren(label, items);
}

function watchInvestigation(panel, graph, inspect) {
  const activity = document.createElement("section");
  document.querySelector(".intro").after(activity);
  activity.textContent = "Waiting for reviewers…";
  let previous = "";
  async function poll() {
    try {
      const response = await fetch("./api/activity.json", {
        cache: "no-store",
      });
      if (!response.ok) throw Error();
      const report = await response.json();
      if (report.digest && report.digest !== graph.snapshot.digest)
        throw Error();
      if (report.finished) {
        renderInvestigation(panel, report, inspect, graph.nodes);
        activity.replaceChildren();
        const jump = document.createElement("button");
        jump.textContent = "Review findings";
        jump.onclick = () => panel.scrollIntoView();
        activity.append(jump);
        const first = report.evidence[0];
        if (first) inspect(first.file);
        return;
      }
      const next = JSON.stringify(report.events);
      if (next !== previous) renderActivity(activity, report.events, true);
      previous = next;
      setTimeout(poll, 350);
    } catch {
      activity.textContent =
        "Review interrupted. Check the terminal for the saved report.";
    }
  }
  poll();
}

function renderInvestigation(container, report, inspect, nodes) {
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  };
  const ranked = nodes
    .filter((n) => n.decisions.importers.length)
    .sort(
      (a, b) =>
        b.decisions.importers.length - a.decisions.importers.length ||
        (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
    )
    .slice(0, 8);
  if (
    report.evidence.length !== ranked.length ||
    report.evidence.some(
      (e, i) =>
        e.id !== "E" + (i + 1) ||
        e.file !== ranked[i].id ||
        e.importers !== ranked[i].decisions.importers.length ||
        e.test_importers !== ranked[i].decisions.direct_tests.length,
    )
  )
    throw new Error("Stale evidence");
  const evidence = new Map(report.evidence.map((e) => [e.id, e]));
  const heading = el("h2", "", "What should we check before handover?");
  const label = el("label", "", "Reviewer ");
  const filter = el("select");
  filter.append(new Option("All reviewers", ""));
  for (const name of report.reviewers) filter.append(new Option(name, name));
  label.append(filter);
  const bar = el("div", "review-bar");
  bar.append(heading, label);
  const list = el("div", "investigation-list");
  list.setAttribute("aria-live", "polite");
  const status = !report.complete
    ? "Incomplete review"
    : evidence.size
      ? "Review finished"
      : "No import evidence";
  container.replaceChildren(
    el(
      "span",
      "review-kicker",
      status + " · " + report.evidence.length + " files selected",
    ),
    bar,
    el(
      "p",
      "",
      "Up to eight files ranked by direct importers. Static links cannot measure coverage. Check every suggestion against the map.",
    ),
  );
  const activity = el("section");
  renderActivity(activity, report.events, false);
  const byPath = new Map(nodes.map((n) => [n.id, n]));
  const security = report.security;
  const provenance = report.provenance;
  const checks = report.challenge;
  const sections = [];
  function card(name, text, files = []) {
    const article = el("article");
    article.append(el("strong", "", name), el("p", "", text));
    for (const file of files) {
      if (!byPath.has(file)) throw Error("Unknown file");
      const btn = el("button", "", file);
      btn.onclick = () => inspect(file);
      article.append(btn);
    }
    return article;
  }
  const brief = el("div", "investigation-list review-brief");
  const licenses = provenance?.licenses || [];
  const top = report.evidence[0];
  const gap = report.evidence.find((e) => !e.test_importers);
  brief.append(
    card(
      "Buyer",
      licenses.length
        ? licenses.length +
            " license signal(s). Which terms apply to the planned distribution?"
        : "Request license evidence for the intended distribution.",
      licenses.slice(0, 1).map((l) => l.path),
    ),
    card(
      "Investor",
      top
        ? top.importers +
            " files depend directly on this module. What would keep releases moving if it changed?"
        : "No resolved import links. Request a dependency inventory.",
      top ? [top.file] : [],
    ),
    card(
      "Engineering",
      gap
        ? "No direct test import here. Which integration run exercises these callers?"
        : "Request a test run for the most connected code. Static links cannot establish coverage.",
      gap ? [gap.file] : top ? [top.file] : [],
    ),
  );
  container.append(activity, brief);
  if (checks)
    sections.push(
      card(
        "Challenge",
        checks.checked +
          " ranked finding(s) checked against the map. " +
          checks.excluded +
          " excluded paths and " +
          checks.unresolved +
          " unresolved imports. Verify runtime use and test results separately.",
      ),
    );
  if (security) {
    sections.push(
      card(
        "Security",
        security.checked +
          " mapped instruction or top-level files checked. " +
          security.groups.length +
          " signal groups. Text matches do not establish execution or safety.",
      ),
    );
    for (const group of security.groups)
      sections.push(
        card(
          "Security",
          group.context +
            " · " +
            group.severity +
            " · " +
            group.kind +
            " · " +
            group.files.length +
            " file(s). Confirm which installation steps actually run.",
          group.files,
        ),
      );
  }
  if (provenance) {
    sections.push(
      card(
        "Provenance",
        provenance.markers.length +
          " files with AI-related commit markers. " +
          (provenance.shallow ? "Shallow history. " : "") +
          "Markers cannot identify who wrote each line. Up to three examples shown.",
        provenance.markers.slice(0, 3),
      ),
    );
    for (const signal of licenses.slice(0, 5))
      sections.push(
        card(
          "Provenance",
          "License signal · " +
            signal.label +
            " · line " +
            signal.line +
            ". Confirm scope with the rights holder.",
          [signal.path],
        ),
      );
    sections.push(
      card(
        "Provenance",
        provenance.matches.length +
          " sets of identical source files in this map. This cannot establish origin or copying. Up to three sets shown.",
      ),
    );
    for (const files of provenance.matches.slice(0, 3)) {
      if (new Set(files.map((f) => byPath.get(f)?.sha256)).size !== 1)
        throw Error("Content mismatch");
      sections.push(
        card(
          "Provenance",
          "Same file contents. Check whether these copies need synchronized updates.",
          files.slice(0, 4),
        ),
      );
    }
  }
  for (const f of report.findings)
    if (f.evidence_ids.length !== 1 || !evidence.has(f.evidence_ids[0]))
      throw Error("Unknown citation");
  if (
    report.reviewers.some((n) =>
      ["Local model", "Claude", "Gemini", "OpenAI"].includes(n),
    )
  )
    container.append(
      el(
        "p",
        "",
        "The optional model selects a file and topic. RepoHunter supplies the question wording.",
      ),
    );
  for (const error of report.errors)
    container.append(
      el("p", "review-warning", error.reviewer + " · " + error.error),
    );
  container.append(list);
  function update() {
    list.replaceChildren();
    for (const f of report.findings) {
      if (filter.value && filter.value !== f.reviewer) continue;
      const row = el("article");
      row.append(el("strong", "", f.reviewer), el("p", "", f.summary));
      for (const id of f.evidence_ids) {
        const e = evidence.get(id);
        const btn = el(
          "button",
          "",
          e ? id + " · " + e.file : "Missing reference",
        );
        btn.disabled = !e;
        if (e) {
          btn.title =
            "Direct importers " +
            e.importers +
            " · Direct test importers " +
            e.test_importers;
          btn.onclick = () => inspect(e.file);
        }
        row.append(btn);
      }
      list.append(row);
    }
    for (const row of sections)
      if (!filter.value || filter.value === row.firstChild.textContent)
        list.append(row);
    if (!list.childElementCount)
      list.append(
        el(
          "p",
          "",
          "No findings returned for this selection. Check the analysis limits.",
        ),
      );
  }
  filter.onchange = update;
  update();
  container.hidden = false;
}
