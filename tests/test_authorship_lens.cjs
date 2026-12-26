const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");

test("authorship lens separates AI-marked, unmarked-after-markers, earlier history and no evidence", () => {
  const c = vm.createContext({ lens: "authorship", largeUntested: false, colors: {} });
  vm.runInContext(
    source.slice(source.indexOf("function lensStyle("), source.indexOf("function draw(")),
    c,
  );
  const a = (ai, human, unmarked) => ({ authorship: { ai, human, unmarked, bot: 0, unknown: 0 } });
  const label = (n) => c.lensStyle(n).label.split(" ·")[0];
  assert.equal(label({}), "No authorship evidence");
  assert.equal(label(a(0, 0, 0)), "No authorship evidence");
  assert.equal(label(a(0, 9, 0)), "No AI marker observed");
  assert.equal(label(a(0, 3, 6)), "Unmarked, not proven human");
  assert.equal(label(a(1, 5, 5)), "Some AI-marked");
  assert.equal(label(a(5, 3, 2)), "Mostly AI-marked");
});

test("model lens colors each file by the declared model with the most lines", () => {
  const graph = { scope: { authorship: { available: true, model_lines: { "Claude Opus 4.8": 50, "AI, model not declared": 40, "Claude Fable 5.2": 9 },
    lines: { ai: 99, human: 10, unmarked: 20, bot: 0, unknown: 1 } } } };
  const c = vm.createContext({ lens: "models", largeUntested: false, colors: {}, graph });
  vm.runInContext(source.slice(source.indexOf("function lensStyle("), source.indexOf("function draw(")), c);
  const file = (model_lines, a) => ({ model_lines, authorship: { ai: 0, human: 0, unmarked: 0, bot: 0, unknown: 0, ...a } });
  const top = c.lensStyle(file({ "Claude Fable 5.2": 7, "Claude Opus 4.8": 2 }, { ai: 9, human: 1 }));
  assert.match(top.label, /^Most lines: Claude Fable 5.2 · 7 of 10 lines/);
  assert.equal(top.color, c.modelTone("Claude Fable 5.2").color);
  assert.equal(c.modelTone("Claude Opus 4.8").name, "Purple");
  assert.equal(c.modelTone("Claude Fable 5.2").name, "Amber");
  assert.equal(c.modelTone("AI, model not declared").name, "Dusk");
  assert.match(c.lensStyle(file(undefined, { human: 4 })).label, /^No AI-marked lines/);
  assert.equal(c.lensStyle({}).label, "No authorship evidence");
  const status = c.modelsStatus();
  assert.match(status, /Purple · Claude Opus 4.8 50 lines \(38%\)/);
  assert.match(status, /self-reported/);
  c.graph = { scope: { authorship: { available: true } } };
  assert.match(c.modelsStatus(), /saved before RepoHunter counted lines per model/);
});
