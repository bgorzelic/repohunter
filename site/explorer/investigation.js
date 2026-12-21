"use strict";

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
  if (report.reviewers.includes("Local model"))
    container.append(
      el(
        "p",
        "",
        "The local model selects a file and topic. RepoHunter supplies the question wording.",
      ),
    );
  for (const error of report.errors)
    container.append(
      el(
        "p",
        "review-warning",
        error.reviewer + " · unavailable or invalid response",
      ),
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
