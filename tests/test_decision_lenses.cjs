const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");
test("lens visuals encode direct direction, diff and unknown analysis separately", () => {
  assert.ok(source.includes("function lensStyle("), "lens styling must exist");
  const c = vm.createContext({
    lens: "blast",
    largeUntested: false,
    selected: "selected.ts",
    colors: { engine: "#38bdf8" },
    graph: {
      nodes: [
        {
          id: "selected.ts",
          decisions: {
            importers: ["up.ts", "both.ts"],
            dependencies: ["down.ts", "both.ts"],
          },
        },
      ],
    },
  });
  vm.runInContext(
    source.slice(
      source.indexOf("function lensStyle("),
      source.indexOf("function draw("),
    ),
    c,
  );
  const node = (id) => ({ id, role: "engine", decisions: {} });
  assert.equal(c.lensStyle(node("up.ts")).label, "Direct importer");
  assert.equal(c.lensStyle(node("down.ts")).label, "Direct dependency");
  assert.equal(c.lensStyle(node("both.ts")).label, "Importer and dependency");
  assert.equal(c.lensStyle(node("unrelated.ts")).alpha, 0.16);
  c.lens = "diff";
  assert.equal(
    c.lensStyle({
      ...node("x"),
      git_status: "Untracked",
      decisions: { changed: true },
    }).label,
    "Untracked",
  );
  assert.equal(
    c.lensStyle({ ...node("x"), decisions: { imports_changed: true } }).label,
    "Imports changed file",
  );
  c.lens = "hotspots";
  assert.equal(
    c.lensStyle({ ...node("x"), decisions: { untested_hotspot: null } }).label,
    "Unknown analysis",
  );
  assert.equal(
    c.lensStyle({ ...node("x"), decisions: { untested_hotspot: true } }).label,
    "No direct test import",
  );
  c.largeUntested = true;
  assert.equal(
    c.lensStyle({
      ...node("large"),
      lines: 150,
      decisions: { analysis_known: true, direct_tests: [] },
    }).alpha,
    1,
  );
  assert.equal(
    c.lensStyle({
      ...node("small"),
      lines: 100,
      decisions: { analysis_known: true, direct_tests: [] },
    }).alpha,
    0.1,
  );
});
