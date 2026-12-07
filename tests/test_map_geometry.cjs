// Exercise the actual projection/layout functions, not copied formulae or source-string expectations.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");
function geometry(flat, nodes = []) {
  const scope = vm.createContext({
    flat,
    graph: { nodes },
    points: [],
    districts: [],
    roles: ["engine", "tests", "interface", "docs", "tools", "config"],
    yaw: -0.5,
    pitch: 1.52,
    width: 1000,
    height: 600,
    zoom: 1,
    role: "all",
    filter: "",
  });
  vm.runInContext(
    source.slice(
      source.indexOf("function visible("),
      source.indexOf("function polygon("),
    ),
    scope,
  );
  scope.layout();
  return scope;
}
test("flat projection is axis-aligned and ignores height and orbit", () => {
  const g = geometry(true);
  const a = g.project(0, 0, 0),
    x = g.project(50, 0, 0),
    z = g.project(0, 0, 50),
    high = g.project(0, 160, 0);
  assert.equal(x.y, a.y);
  assert.equal(z.x, a.x);
  assert.equal(high.x, a.x);
  assert.equal(high.y, a.y);
});
test("uneven districts never overlap and all files stay inside their district", () => {
  const nodes = Array.from({ length: 1200 }, (_, i) => ({
    id: `src/${i}.ts`,
    role: i < 750 ? "engine" : "docs",
    lines: 100,
  }));
  const g = geometry(false, nodes);
  assert.ok(
    g.districts.length >= 2,
    "layout must expose its actual district bounds",
  );
  for (const p of g.points) {
    const d = g.districts.find((d) => d.role === p.role);
    assert.ok(Math.abs(p.x - d.x) + 12 < d.w / 2);
    assert.ok(Math.abs(p.z - d.z) + 12 < d.d / 2);
  }
  for (let i = 0; i < g.districts.length; i++)
    for (const b of g.districts.slice(i + 1)) {
      const a = g.districts[i];
      assert.ok(
        Math.abs(a.x - b.x) >= (a.w + b.w) / 2 ||
          Math.abs(a.z - b.z) >= (a.d + b.d) / 2,
      );
    }
  for (const p of g.points)
    for (const y of [0, p.h]) {
      const q = g.project(p.x, y, p.z);
      assert.ok(
        q.x >= 10 && q.x <= 990 && q.y >= 10 && q.y <= 590,
        `building outside initial viewport: ${q.x},${q.y}`,
      );
    }
});
