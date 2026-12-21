"use strict";

// Render only text nodes from repository evidence. The standalone copy has no scripts.
function saveDiligence(report) {
  const copy = report.cloneNode(true);
  copy.querySelectorAll("button").forEach((b) => b.remove());
  const html = `<!doctype html><html lang="en"><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>RepoHunter | Code due diligence</title>
    <style>
      body{font:16px/1.5 system-ui;color:#373d48;margin:4% auto;max-width:880px;padding:0 5%;overflow-wrap:anywhere}
      section{border-top:1px solid #abbacb;margin-top:2rem}
      code,small{display:block} h3,.dd-kicker,strong{color:#555e6f}
      .dd-stats{display:flex;flex-wrap:wrap;gap:2rem}.dd-stats strong{display:block;font-size:1.8rem}
      .dd-row{padding:.5rem 0;border-bottom:1px solid #dae1e9}
      table{table-layout:fixed;width:100%;border-collapse:collapse}th,td{padding:.5em;text-align:left;border-bottom:1px solid #999}meter{margin-right:1em} .dd-item,.dd-row{break-inside:avoid}h2,h3{break-after:avoid}
    </style><body>${copy.outerHTML}</body></html>`;
  const link = element("a");
  link.href = URL.createObjectURL(
    new Blob([html], { type: "text/html;charset=utf-8" }),
  );
  link.download = "repohunter-due-diligence.html";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

function initDiligence(map, review, locate, comparison) {
  initBuyer(map);
  const panel = $("diligence"),
    report = $("dd-report");
  const add = (parent, tag, text, cls) => {
    const node = element(tag, text, cls);
    parent.append(node);
    return node;
  };
  const action = (parent, label, fn) => {
    add(parent, "button", label).onclick = () => {
      close();
      fn();
    };
  };
  const row = (parent, path) => {
    const line = add(parent, "div", undefined, "dd-row");
    add(line, "code", path);
    action(line, "Inspect in 3-D", () => locate(path));
    return line;
  };
  const section = (num, title) => {
    const group = add(report, "section");
    add(group, "p", num, "dd-kicker");
    add(group, "h2", title);
    return group;
  };
  function compareEvidence(current, other) {
    const group = section("Comparison", "Repository changes");
    const base = other.earlier;
    const diff = other.result;
    const repo =
      typeof base.repository === "string" ? base.repository : "Other map";
    const earlier = diligenceMetrics(base);
    const hasEdges = Array.isArray(base.edges);
    const table = add(group, "table", undefined, "dd-table");
    const top = add(add(table, "thead"), "tr");
    const name = (g) =>
      typeof g.snapshot?.head === "string"
        ? g.snapshot.head.slice(0, 8)
        : "unknown";
    for (const text of [
      "Evidence",
      repo + " · " + name(base),
      map.repository + " · " + name(map),
      "Δ",
    ])
      add(top, "th", text).scope = "col";
    const body = add(table, "tbody");
    function metric(label, left, right) {
      const row = add(body, "tr");
      add(row, "th", label).scope = "row";
      const known = Number.isFinite(left) && Number.isFinite(right);
      for (const value of [left, right, known ? right - left : null]) {
        const str = Number.isFinite(value) ? String(value) : "—";
        add(row, "td", str);
      }
      if (known && right > left)
        row.lastChild.textContent = "+" + (right - left);
    }
    const canReview = (g) =>
      g.nodes.some(
        (n) =>
          n?.decisions?.analysis_known === true &&
          Array.isArray(n.decisions.direct_tests),
      );
    metric("Mapped files", earlier.files, current.files);
    metric(
      "Import links",
      hasEdges ? earlier.connections : null,
      current.connections,
    );
    metric(
      "Cyclic groups",
      hasEdges ? earlier.cycles.length : null,
      current.cycles.length,
    );
    metric(
      "Test review",
      canReview(base) ? earlier.reviewGaps.length : null,
      canReview(map) ? current.reviewGaps.length : null,
    );
    metric("Parse errors", base.scope?.parse_errors, map.scope.parse_errors);
    metric(
      "Scripts without analysis",
      base.scope?.script_structure_only,
      map.scope.script_structure_only,
    );
    metric(
      "Largest commit share (%)",
      base.scope?.authorship?.continuity?.largest_share_pct,
      map.scope.authorship?.continuity?.largest_share_pct,
    );
    if (
      base.scope?.dependency_audit?.source ===
        map.scope.dependency_audit?.source &&
      map.scope.dependency_audit
    )
      metric(
        "Flagged packages",
        base.scope.dependency_audit.affected,
        map.scope.dependency_audit.affected,
      );
    add(
      group,
      "p",
      `Open minus comparison · ${diff.added.length} added, ${diff.changed.length} changed, ${diff.removed.length} removed by file path and hash. Missing measures show as —. Check scope before interpreting any difference.`,
    );
    if (repo !== map.repository)
      add(
        group,
        "strong",
        "Different repositories. Differences describe the two maps and do not establish a trend.",
      );
    if (
      base.snapshot?.analyzer !== map.snapshot.analyzer ||
      base.scope?.typescript_version !== map.scope.typescript_version
    )
      add(
        group,
        "p",
        "Analysis tools differ. Parser changes can affect the counts.",
      );
    if (canReview(base) && canReview(map) && repo === map.repository) {
      const before = new Set(earlier.reviewGaps);
      const added = current.reviewGaps.filter((x) => !before.has(x));
      const now = new Set(current.reviewGaps);
      const removed = earlier.reviewGaps.filter((x) => !now.has(x));
      add(
        group,
        "h3",
        `Test review changes · ${added.length} entered, ${removed.length} left`,
      );
      for (const path of added.slice(0, 10)) row(group, path);
      if (added.length > 10) add(group, "p", "First 10 new candidates shown.");
      if (removed.length)
        add(
          group,
          "p",
          "Leaving this list can reflect scope, file removal or a new test link. Confirm behavior directly.",
        );
    }
  }

  function intelligence(m) {
    const group = section(
      "Repository intelligence",
      "What should we verify before adoption?",
    );
    const { authorship, dependency_audit: audit } = map.scope;
    const history = authorship?.continuity;
    add(group, "h3", "Maintenance and handover");
    const when = new Date(history?.latest_author_time * 1000);
    if (history && Number.isFinite(when.getTime())) {
      add(
        group,
        "p",
        `Latest author date in the last ${history.window} history records · ${when.toISOString().slice(0, 10)} UTC. ${authorship.shallow ? "Shallow history. " : ""}This is an activity signal only.`,
      );
    }
    const pct = history?.largest_share_pct;
    if (Number.isFinite(pct) && !authorship.shallow) {
      add(
        group,
        "p",
        `One author address accounts for ${pct}% of ${history.sample} sampled commits after filtering recognized bots. Addresses can be shared or split and merge strategies can distort this figure. It does not establish ownership.`,
      );
      if (pct >= 50)
        add(
          group,
          "strong",
          "Handover check · Ask a second maintainer to demonstrate a release and recovery from a failed deployment.",
        );
    } else
      add(
        group,
        "p",
        "Commit concentration unavailable. Use a full history with at least five eligible commits.",
      );
    add(group, "h3", "Dependency advisories");
    if (audit && Number.isInteger(audit.affected)) {
      add(
        group,
        "p",
        `${audit.source} · Flagged package records · ${audit.affected}. ${
          audit.severity
            ? Object.entries(audit.severity)
                .map(([key, n]) => key + " " + n)
                .join(" · ")
            : audit.checked + " checked, " + audit.skipped + " skipped."
        }`,
      );
      add(group, "code", "Supplied audit SHA-256 · " + audit.sha256);
      add(
        group,
        "p",
        "Confirm the supplied file covers this revision and production dependencies. RepoHunter did not independently rescan or verify the audit.",
      );
    } else
      add(
        group,
        "p",
        "No audit supplied. Request a current dependency audit for the deployed build. Import existing npm audit v2 or pip-audit JSON with --audit.",
      );
    add(group, "h3", "Questions for the review meeting");
    const list = add(group, "ul");
    add(
      list,
      "li",
      "Buyer · Request evidence of rights to the code, third-party licenses and any exclusions before signing off.",
    );
    add(
      list,
      "li",
      "Investor · Ask who can operate and maintain the product after a handover. Verify that access and runbooks transfer.",
    );
    add(
      list,
      "li",
      m.hubs.length
        ? "Engineering · Trace the callers of " +
            m.hubs[0].path +
            " and demonstrate regression tests for a change."
        : "Engineering · Confirm language support and trace a request from entry point to storage.",
    );
  }

  function render() {
    report.replaceChildren();
    const m = diligenceMetrics(map);
    const { scope, snapshot } = map;
    const license = scope.licensing;
    const paths = new Set(map.nodes.map((n) => n.id));
    const signals = Array.isArray(license?.signals)
      ? license.signals.filter(
          (s) =>
            s &&
            paths.has(s.path) &&
            Number.isInteger(s.line) &&
            s.line > 0 &&
            typeof s.label === "string",
        )
      : [];
    const roots = signals.filter((s) => s.basis === "license-text");
    const ids = new Set(signals.map((s) => s.label));
    const knownTests = map.nodes.some(
      (n) =>
        n.decisions?.analysis_known === true &&
        Array.isArray(n.decisions.direct_tests),
    );
    const lead = m.hubs[0];
    add(report, "p", "RepoHunter   /   Code due diligence", "dd-kicker");
    const title = add(report, "h1", map.repository);
    if (credit) add(report, "p", "Prepared by " + credit, "dd-credit");
    if (audience) add(report, "p", "Prepared for " + audience, "dd-credit");
    title.id = "dd-title";
    title.tabIndex = -1;
    add(
      report,
      "code",
      `${snapshot.head.slice(0, 12)}  ·  ${snapshot.state}  ·  ${snapshot.observed_at.split(".")[0].replace("T", " ")}${snapshot.observed_at.endsWith("+00:00") ? " UTC" : ""}`,
    );
    const stats = add(report, "div", undefined, "dd-stats");
    for (const [value, label] of [
      [m.files, "Mapped files"],
      [m.connections, "Import links"],
      [m.cycles.length, "Cyclic groups"],
      [review.issues.length, "Action items"],
    ]) {
      const stat = add(stats, "div");
      add(stat, "strong", value);
      add(stat, "span", label);
    }
    $("dd-compare").textContent = comparison()
      ? "Clear comparison"
      : "Compare map";
    if (comparison()) compareEvidence(m, comparison());
    const summary = section(
      "01   /   Executive brief",
      "What needs a decision?",
    );
    const decision = (topic, detail) => {
      const p = add(summary, "p");
      add(p, "strong", topic + "  ");
      p.append(detail);
    };
    decision(
      "Change risk.",
      lead
        ? `Check ${lead.path} before changing its interface. ${lead.importers} files import it directly. ${m.cycles.length ? "Review mutually dependent files together." : ""}`
        : "No direct internal import links were resolved. Check language support and the files included before estimating change risk.",
    );
    decision(
      "License review.",
      !license
        ? "This snapshot predates license analysis. Rebuild it to collect evidence."
        : !roots.length
          ? "No eligible root license file was analyzed. Request the applicable terms before reuse."
          : ids.size > 1 || ids.has("Unidentified") || ids.has("Unresolved")
            ? "Mixed or unidentified license signals need manual review before reuse."
            : `Root text resembles ${roots[0].label}. Verify the complete terms and third-party notices before reuse.`,
    );
    decision(
      "Testing.",
      !knownTests
        ? "Direct test evidence unavailable. Request a test run."
        : `${m.reviewGaps.length} large files lack a direct test import in this map. Confirm indirect and integration tests with the maintainers. Static links cannot measure coverage.`,
    );
    if (
      scope.parse_errors ||
      scope.script_structure_only ||
      map.unresolved_imports.length ||
      !m.analyzed
    )
      decision(
        "Incomplete evidence.",
        `${m.analyzed} files parsed. ${map.unresolved_imports.length} unresolved JS/TS import records, which can include external packages. Check the analysis limits before estimating work.`,
      );
    const start =
      review.issues.find((i) => review.choices.get(i.path) === "Planned") ||
      review.issues.find((i) => review.choices.get(i.path) !== "Deferred");
    if (start) decision("Start here.", start.path + " — " + start.fix);
    action(summary, "Review action plan", review.open);
    intelligence(m);
    const origin = section(
      "02   /   Origin and permissions",
      "What can we verify?",
    );
    const p = (group, text) => add(group, "p", text);
    add(origin, "h3", "License evidence");
    p(
      origin,
      license
        ? `${license.sources_checked} tracked source files checked for SPDX comment headers in the first 40 lines. Root text checks cover LICENSE and LICENSE.md only. Dependencies and custom terms need separate review.`
        : "License evidence unavailable.",
    );
    for (const s of signals)
      add(
        origin,
        "code",
        `${s.path}:${s.line} · ${s.label} · ${s.basis === "license-text" ? "text cues" : "header"}`,
      );
    const a = scope.authorship;
    add(origin, "h3", "AI declarations");
    p(
      origin,
      a?.available
        ? `${a.ai_commits} of ${a.commits_scanned} scanned commits carry AI markers. ${a.shallow ? "Shallow history. " : ""}${a.unattributed_files ?? "Unknown"} files without attribution. Markers can be incomplete. They cannot prove which model or person wrote a line.`
        : "Commit evidence unavailable.",
    );
    if (a?.available && a.declarations) {
      for (const [key, label] of [
        ["tools", "Tools"],
        ["models", "Models"],
      ]) {
        const entries = Object.entries(a.declarations[key] || {}).filter(
          ([, count]) => Number.isInteger(count),
        );
        if (entries.length)
          add(
            origin,
            "code",
            label +
              " · " +
              entries
                .map(([name, count]) => name + " (" + count + ")")
                .join(", "),
          );
      }
      p(
        origin,
        `Explicit human involvement markers · ${a.declarations.human_involvement ?? "unknown"}. Conflicting declarations · ${a.declarations.conflicts ?? "unknown"}.`,
      );
    }
    add(origin, "h3", "Shared code");
    const other = comparison();
    if (other) {
      p(
        origin,
        `Compared with ${other.repository || "unnamed snapshot"} · ${other.snapshot?.head || "unknown revision"} · ${other.snapshot?.digest || "unknown digest"}. ${other.identical} identical nonempty files by hash. ${other.partial ? other.matches.size - other.identical + " possible partial matches by shared line windows." : "Partial comparison disabled."} Similarity alone cannot establish copying or direction.`,
      );
      if (other.matches.size > 10)
        p(
          origin,
          "First 10 matching paths shown. Open Shared code on the map to inspect more.",
        );
      for (const [path, match] of [...other.matches].slice(0, 10))
        add(
          origin,
          "code",
          `${path} → ${match.path} · ${match.exact ? "exact" : match.count + " shared windows"}`,
        );
    } else {
      p(
        origin,
        "No comparison loaded. Supply another map to compare file hashes. Generate both maps with --reuse to check partial matches.",
      );
      action(origin, "Compare another map", () => $("compare-file").focus());
    }
    const tech = section(
      "03   /   Developer evidence",
      "Where would a change spread?",
    );
    p(
      tech,
      `${m.declarations} resolved source-to-target references form ${m.connections} distinct directed links. The bars show up to five files by direct importer count, relative to the largest. Mock and self links are excluded.`,
    );
    for (const hub of m.hubs) {
      const line = row(tech, hub.path);
      const meter = element("meter");
      meter.max = lead.importers;
      meter.value = hub.importers;
      meter.setAttribute("aria-label", "Direct importers");
      line.insertBefore(meter, line.lastChild);
      line.insertBefore(
        element("span", hub.importers + " importers"),
        line.lastChild,
      );
    }
    add(tech, "h3", "Circular dependencies · " + m.cycles.length);
    p(
      tech,
      "Each group has paths in both directions between all members. Check initialization and test the group together. Static cycles alone do not show runtime failure.",
    );
    for (const group of m.cycles)
      row(tech, group[0]).append(element("span", group.slice(1).join(" · ")));
    add(
      tech,
      "h3",
      "Test review · " + (knownTests ? m.reviewGaps.length : "unknown"),
    );
    p(
      tech,
      "Parsed engine, interface and tooling files over 100 lines with known analysis and no direct test imports. Confirm coverage with a test run.",
    );
    for (const path of m.reviewGaps) row(tech, path);
    const plan = section("04   /   Recommended work", "Action plan");
    if (!review.issues.length)
      p(
        plan,
        "No improvement rules triggered. Check omitted files and run the project tests.",
      );
    for (const item of review.issues) {
      const block = add(plan, "div", undefined, "dd-item");
      add(
        block,
        "h3",
        ["", "First", "Next", "Later"][item.priority] +
          " · " +
          item.title +
          " · " +
          (review.choices.get(item.path) || "Undecided"),
      );
      const line = row(block, item.path);
      action(line, "Prepare assignment", () => review.prepare(item.path));
      p(block, item.impact + " " + item.evidence);
      p(block, item.fix);
      add(block, "strong", "Verify · " + item.check);
    }
    const methods = section("05   /   Audit trail", "Snapshot and limits");
    p(
      methods,
      `${m.analyzed} of ${m.files} files parsed for imports. ${scope.parse_errors ?? "Unknown"} parse errors. ${scope.script_structure_only ?? "Unknown"} scripts mapped as structure only. ${map.unresolved_imports.length} unresolved JS/TS import records. ${map.excluded.length} excluded paths recorded.`,
    );
    if (Array.isArray(map.external_modules))
      p(
        methods,
        `Python · ${new Set(map.external_modules).size} distinct top-level names recorded outside the map. This can include standard library modules. The list is partial and does not establish missing dependencies.`,
      );
    const omitted = Object.entries(scope.omitted_source_types).map(
      ([ext, count]) => ext + " (" + count + ")",
    );
    if (omitted.length)
      p(methods, "Omitted source files · " + omitted.join(", "));
    if (scope.typescript_status) p(methods, scope.typescript_status);
    add(methods, "code", "Observed · " + snapshot.observed_at);
    add(methods, "code", "Commit · " + snapshot.head);
    add(methods, "code", "Map digest · " + snapshot.digest);
    p(
      methods,
      "Static evidence only. No code execution, security certification, legal clearance or proof of authorship. Check paths and metadata before sharing.",
    );
  }
  function close() {
    panel.hidden = true;
    $("dd-custom").hidden = true;
    $("dd-status").textContent = "";
    picker.value = "";
    comparisonId++;
    document.body.classList.remove("dd-active");
    $("diligence-open").focus();
  }
  function open() {
    render();
    document.body.classList.add("dd-active");
    panel.hidden = false;
    window.scrollTo(0, 0);
    $("dd-title").focus({ preventScroll: true });
  }
  let credit = typeof map.brief?.by === "string" ? map.brief.by : "";
  let audience = typeof map.brief?.for === "string" ? map.brief.for : "";
  $("dd-brand").onclick = () => {
    $("dd-custom").hidden = !$("dd-custom").hidden;
    $("dd-by").value = credit;
    $("dd-for").value = audience;
    if (!$("dd-custom").hidden) $("dd-by").focus();
  };
  $("dd-apply").onclick = () => {
    credit = $("dd-by").value.trim();
    audience = $("dd-for").value.trim();
    $("dd-custom").hidden = true;
    open();
  };
  const picker = element("input");
  picker.type = "file";
  picker.accept = ".json,application/json";
  picker.hidden = true;
  panel.append(picker);
  $("dd-compare").onclick = () => {
    if (comparison()) {
      clearComparison();
      $("dd-status").textContent = "Comparison removed.";
      open();
    } else picker.click();
  };
  picker.onchange = async () => {
    if (!picker.files.length) return;
    await readComparison(picker.files[0]);
    picker.value = "";
    $("dd-status").textContent = comparison()
      ? "Comparison loaded."
      : $("compare-status").textContent;
    if (!panel.hidden) open();
  };
  $("diligence-open").disabled = false;
  $("diligence-open").onclick = open;
  $("dd-back").onclick = close;
  $("dd-save").onclick = () => saveDiligence(report);
  $("dd-print").onclick = () => window.print();
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape") close();
  });
  if (
    location.hash === "#diligence" ||
    document.body.hasAttribute("data-diligence")
  )
    open();
}
