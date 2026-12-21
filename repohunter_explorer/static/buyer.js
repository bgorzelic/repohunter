"use strict";

// The only boundary between the private graph and the outgoing document.
// Never copy labels, identifiers, notes, HTML or the graph into a brief.
function buyerFacts(map) {
  const m = diligenceMetrics(map);
  function band(n) {
    if (!Number.isSafeInteger(n) || n < 0) return "Unknown";
    if (n < 5) return "Under 5";
    if (n < 20) return "5–19";
    if (n < 100) return "20–99";
    if (n < 500) return "100–499";
    return "500+";
  }
  const snapshot = map.snapshot || {};
  const raw = snapshot.observed_at;
  const date =
    typeof raw === "string" &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(raw)
      ? Date.parse(raw)
      : NaN;
  const version = snapshot.scanner_version;
  const parsed = (Array.isArray(map.nodes) ? map.nodes : []).filter((n) =>
    ["python-ast", "typescript-ast"].includes(n?.analysis),
  );
  const testData =
    parsed.length > 0 &&
    parsed.every(
      (n) =>
        n.decisions?.analysis_known === true &&
        Array.isArray(n.decisions.direct_tests) &&
        Number.isSafeInteger(n.lines) &&
        typeof n.role === "string",
    );
  const gaps = [];
  if (!m.files || m.files > m.analyzed) gaps.push("Analysis is incomplete");
  if (!Array.isArray(map.excluded) || !map.scope?.omitted_source_types)
    gaps.push("Exclusions unknown");
  else if (
    map.excluded.length ||
    Object.keys(map.scope.omitted_source_types).length
  )
    gaps.push("Files excluded");
  if (!Array.isArray(map.unresolved_imports))
    gaps.push("Import resolution unknown");
  else if (map.unresolved_imports.length) gaps.push("Unresolved imports");
  if (map.scope?.parse_errors) gaps.push("Parse failures");
  if (!testData) gaps.push("Test evidence incomplete");
  return {
    observed:
      Number.isFinite(date) && date <= Date.now()
        ? new Date(date).toISOString().slice(0, 10)
        : "Unknown",
    version:
      typeof version === "string" && /^\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(version)
        ? version
        : "Unknown",
    state:
      snapshot.state === "clean"
        ? "Reported clean"
        : snapshot.state === "modified"
          ? "Includes uncommitted changes"
          : "Unknown",
    limits: gaps.length
      ? gaps.join(" · ")
      : "Only included files were assessed",
    size: band(m.files || null),
    cycles: band(
      m.analyzed && Array.isArray(map.edges) ? m.cycles.length : null,
    ),
    tests: band(testData ? m.reviewGaps.length : null),
  };
}

const buyerSections = [
  [
    "size",
    "Mapped files",
    "Files included in this snapshot, including files mapped by structure alone.",
    "Which services or repositories sit outside this snapshot?",
  ],
  [
    "cycles",
    "Circular dependencies",
    "Groups of files that import one another directly or through other files. Cycles can make changes harder to isolate.",
    "Which changes require coordinated releases?",
  ],
  [
    "tests",
    "Test review",
    "Parsed engine, interface and tooling files over 100 lines with no direct test import observed. Indirect tests may exist.",
    "Can the seller demonstrate a relevant test on the reviewed revision?",
  ],
];

// One stylesheet for the isolated preview and its script-free portable copy.
const buyerStyle = [
  "article{font:15px/1.5 system-ui,sans-serif;background:#fff;color:#203042;max-width:760px;margin:auto;overflow-wrap:anywhere;color-scheme:light}",
  "header{background:#122838;color:white;padding:24px 6%;border-top:5px solid #a9ed58}",
  "header strong{color:#bcf587;text-transform:uppercase;font:700 12px/1.5 ui-monospace,monospace;letter-spacing:.1em}",
  "h1{margin:10px 0 2px;font-size:clamp(24px,4vw,34px);line-height:1.1;letter-spacing:-.04em}",
  "section,footer{padding:16px 6%;border-bottom:1px solid #dce5e9;break-inside:avoid}",
  "h2{margin:0;font-size:17px;line-height:1.35}p{margin:5px 0 0}",
  "b{color:#106153;display:inline-block;background:#e1f6ee;border-radius:5px;padding:3px 10px;margin-right:10px}",
  "aside{margin-top:8px;color:#116152;font-weight:600}footer{background:#f1f5f7;color:#344659;font-size:14px}",
  "@media print{header,header strong{color:#122838;background:white}article{font-size:12px}section,footer,header{padding:10px 3%}}",
].join("\n");

function buyerArticle(facts, selected, today) {
  const paper = document.createElement("article");
  function add(parent, tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }
  const header = add(paper, "header");
  add(header, "strong", "RepoHunter  /  Seller-selected");
  add(header, "h1", "Technical review brief");
  add(header, "p", "Static snapshot · Prepared " + today + " UTC");
  const scope = add(paper, "section");
  add(scope, "h2", "Partial evidence");
  add(
    scope,
    "p",
    (facts.observed === "Unknown"
      ? "Scan date unknown"
      : "Scanned " + facts.observed + " UTC") +
      " · Scanner version " +
      facts.version +
      " · " +
      facts.state,
  );
  add(scope, "p", facts.limits + ".");
  if (facts.observed !== today)
    add(
      scope,
      "p",
      "This snapshot may be stale. Ask for a new scan before relying on it.",
    );
  add(
    scope,
    "p",
    "The seller selected this evidence. Confirm the revision and request a fresh scan if it has changed. This file cannot establish current behavior, test coverage, ownership or security.",
  );
  const withheld = [];
  for (const [key, title, detail, question] of buyerSections) {
    if (!selected.has(key)) {
      withheld.push(title);
      continue;
    }
    const section = add(paper, "section");
    const heading = add(section, "h2");
    add(heading, "b", facts[key]);
    heading.append(title);
    add(section, "p", detail);
    add(section, "aside", question);
  }
  const footer = add(paper, "footer");
  add(footer, "strong", "Disclosure limits");
  if (withheld.length)
    add(footer, "p", "Withheld categories · " + withheld.join(", "));
  add(
    footer,
    "p",
    "Small counts include zero. Unknown means evidence was unavailable. Source, paths, identities, identifiers, notes, comparisons and raw results are omitted. This editable copy has no independent verification.",
  );
  return paper;
}

function initBuyer(map) {
  const dialog = $("buyer-dialog"),
    preview = $("buyer-preview");
  const root = preview.shadowRoot || preview.attachShadow({ mode: "open" });
  if ("adoptedStyleSheets" in root) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(buyerStyle);
    root.adoptedStyleSheets = [sheet];
  }
  const options = Array.from(dialog.querySelectorAll("[data-section]"));
  const approve = $("buyer-approve"),
    save = $("buyer-save");
  let facts, html;
  function render() {
    approve.checked = false;
    save.disabled = true;
    const selected = new Set(
      options.filter((o) => o.checked).map((o) => o.dataset.section),
    );
    approve.disabled = !selected.size;
    $("buyer-count").textContent =
      selected.size + " of " + options.length + " selected";
    const paper = buyerArticle(
      facts,
      selected,
      new Date().toISOString().slice(0, 10),
    );
    root.replaceChildren(paper);
    preview.scrollTop = 0;
    html =
      '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
      "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">" +
      '<meta name="viewport" content="width=device-width, initial-scale=1">' +
      "<title>RepoHunter | Technical review brief</title><style>body{margin:0;background:#eef2f5}" +
      buyerStyle +
      "</style></head><body>" +
      paper.outerHTML +
      "</body></html>";
  }
  $("dd-buyer").onclick = () => {
    facts = buyerFacts(map);
    for (const option of options) option.checked = false;
    render();
    dialog.showModal();
    dialog.scrollTop = 0;
  };
  for (const option of options) option.onchange = render;
  approve.onchange = () => {
    save.disabled = approve.disabled || !approve.checked;
  };
  $("buyer-cancel").onclick = () => dialog.close();
  dialog.onclose = () => {
    html = null;
    facts = null;
    root.replaceChildren();
    approve.checked = false;
    save.disabled = true;
    $("dd-buyer").focus();
  };
  save.onclick = () => {
    if (!dialog.open || !html || save.disabled || !approve.checked) return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([html], { type: "text/html;charset=utf-8" }),
    );
    link.download = "repohunter-buyer-brief.html";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    dialog.close();
  };
}
