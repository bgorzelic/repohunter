const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("repohunter_explorer/static/app.js", "utf8");
function run(code) {
  const context = vm.createContext({});
  vm.runInContext(
    source
      .slice(
        source.indexOf("function visible("),
        source.indexOf("function polygon("),
      )
      .replace("function layout()", "function layout()"),
    context,
  );
  return vm.runInContext(code, context);
}
test("city layouts contain only visible files and preserve folder neighborhoods", () => {
  const out =
    run(`roles=['engine','tests','interface','docs','tools','config']; role='all'; filter='intelligence/src';
    graph={nodes:[{id:'intelligence/src/a.ts',role:'engine',lines:100},{id:'intelligence/src/api/b.ts',role:'engine',lines:80},{id:'other/c.py',role:'tests',lines:1}]};
    points=[]; districts=[]; projectionFit=null; layout();
    JSON.stringify({ids:points.map(p=>p.id), neighborhoods:districts.flatMap(d=>d.neighborhoods.map(n=>n.path)),bounds:mapBounds});`);
  const result = JSON.parse(out);
  assert.deepEqual(result.ids, [
    "intelligence/src/a.ts",
    "intelligence/src/api/b.ts",
  ]);
  assert.deepEqual(result.neighborhoods, [
    "intelligence/src",
    "intelligence/src/api",
  ]);
  assert.ok(Number.isFinite(result.bounds.x));
});
test("selected connections suppress unrelated arcs without changing the graph", () => {
  const context = vm.createContext({});
  vm.runInContext(
    source.slice(
      source.indexOf("function connectionVisible("),
      source.indexOf("function draw()"),
    ),
    context,
  );
  assert.equal(
    vm.runInContext(
      `connections='selected'; selected='a'; connectionVisible({source:'b',target:'c'})`,
      context,
    ),
    false,
  );
  assert.equal(
    vm.runInContext(`connectionVisible({source:'a',target:'c'})`, context),
    true,
  );
  assert.equal(
    vm.runInContext(
      `connections='all'; connectionVisible({source:'b',target:'c'})`,
      context,
    ),
    true,
  );
  assert.equal(
    vm.runInContext(
      `connections='none'; connectionVisible({source:'a',target:'c'})`,
      context,
    ),
    false,
  );
});

test("empty and single-file city projections remain finite", () => {
  for (const nodes of [[], [{ id: "a.ts", role: "engine", lines: 100 }]]) {
    const result = JSON.parse(
      run(
        `roles=['engine'];role='all';filter='';graph={nodes:${JSON.stringify(nodes)}};points=[];districts=[];projectionFit=null;flat=false;yaw=-0.5;pitch=0.72;width=1000;height=600;zoom=1;layout();JSON.stringify(project(0,0,0));`,
      ),
    );
    assert.ok(Number.isFinite(result.x) && Number.isFinite(result.y));
  }
});

function renderingHelpers() {
  const context = vm.createContext({});
  vm.runInContext(
    source.slice(
      source.indexOf("function connectionVisible("),
      source.indexOf("function draw()"),
    ),
    context,
  );
  return context;
}
test("walls paint far to near in every orbit quadrant", () => {
  const c = renderingHelpers();
  for (const yaw of [0, Math.PI / 2, Math.PI, -Math.PI / 2]) {
    c.angle = yaw;
    const depths = JSON.parse(
      vm.runInContext(
        `
      base=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,z])=>({x,y:z,depth:x*Math.sin(angle)+z*Math.cos(angle)}));
      top=base.map(p=>({...p,y:p.y-2,depth:p.depth+0.5}));
      JSON.stringify(orderedWalls(base,top).map(f=>f.vertices.reduce((s,p)=>s+p.depth,0)/4));`,
        c,
      ),
    );
    assert.deepEqual(
      depths,
      [...depths].sort((a, b) => a - b),
    );
  }
});
test("lens walls retain dark and light shading without changing hue channels arbitrarily", () => {
  const c = renderingHelpers();
  assert.equal(vm.runInContext(`shade('#55d5ee',0.5)`, c), "#2b6b77");
  assert.notEqual(
    vm.runInContext(`shade('#55d5ee',0.5)`, c),
    vm.runInContext(`shade('#55d5ee',0.75)`, c),
  );
});
test("hidden neighbor count deduplicates declarations and ignores unrelated edges", () => {
  const c = renderingHelpers();
  assert.equal(
    vm.runInContext(
      `hiddenNeighborCount([{source:'a',target:'b'},{source:'a',target:'b'},{source:'c',target:'a'},{source:'x',target:'y'}],'a',new Set(['a','c']))`,
      c,
    ),
    1,
  );
});
test("mock edges are never import arcs and filter notices appear in every mode", () => {
  const c = renderingHelpers();
  const out = JSON.parse(
    vm.runInContext(
      `var connections, selected='a'; var edges=[{source:'t',target:'a',kind:'mock'},{source:'b',target:'a',kind:'import'},{source:'a',target:'c',kind:'dynamic-import'}];
      JSON.stringify(['all','selected','none'].map(m=>{connections=m; return edges.map(connectionVisible)}).concat([
        filterNotice(edges,'a',new Set(['a','b','c'])), filterNotice(edges,'a',new Set(['a','b'])), filterNotice(edges,'a',new Set(['b']))]))`,
      c,
    ),
  );
  assert.deepEqual(out.slice(0, 3), [
    [false, true, true],
    [false, true, true],
    [false, false, false],
  ]);
  assert.equal(out[3], "");
  assert.equal(out[4], " · 1 selected neighbors outside filter");
  assert.equal(
    out[5],
    " · selected file outside filter · 1 selected neighbors outside filter",
  );
});
test("inspector rows prefer value declarations and label type-only and dynamic evidence", () => {
  const c = renderingHelpers();
  const out = JSON.parse(
    vm.runInContext(
      `JSON.stringify(preferredEdges([
        {source:'g.ts',target:'a',line:5,kind:'import',evidence:'typescript-ast'},
        {source:'g.ts',target:'a',line:7,kind:'import',evidence:'typescript-ast',type_only:true},
        {source:'t.ts',target:'a',line:2,kind:'import',evidence:'typescript-ast',type_only:true},
        {source:'m.test.ts',target:'a',line:3,kind:'mock',evidence:'typescript-ast'},
        {source:'d.ts',target:'a',line:9,kind:'dynamic-import',evidence:'typescript-ast'}],'source').map(edgeNote))`,
      c,
    ),
  );
  assert.deepEqual(out, [
    "g.ts:5 · typescript-ast",
    "t.ts:2 · typescript-ast · type-only declaration",
    "d.ts:9 · typescript-ast · dynamic import()",
  ]);
});
test("labels with off-canvas anchors are dropped instead of clamped", () => {
  const c = renderingHelpers();
  assert.deepEqual(
    JSON.parse(
      vm.runInContext(
        `JSON.stringify([onCanvas({x:10,y:10},100,100),onCanvas({x:-5,y:10},100,100),onCanvas({x:10,y:140},100,100)])`,
        c,
      ),
    ),
    [true, false, false],
  );
});

test("1-hop focus keeps only the selection and its direct neighbors, and clearing it restores the rest", () => {
  const context = vm.createContext({});
  vm.runInContext(
    source.slice(
      source.indexOf("function visible("),
      source.indexOf("function polygon("),
    ) +
      source.slice(
        source.indexOf("function neighborhood("),
        source.indexOf("function setFocus("),
      ),
    context,
  );
  const out = JSON.parse(
    vm.runInContext(
      `roles=['engine'];role='all';filter='';
      graph={nodes:['a','b','c','d'].map((id)=>({id,role:'engine',lines:10})),
             edges:[{source:'a',target:'b'},{source:'c',target:'a'},{source:'c',target:'d'}]};
      const all=graph.nodes.filter(visible).map((n)=>n.id);
      focusSet=neighborhood('a');
      const focused=graph.nodes.filter(visible).map((n)=>n.id);
      filter='b';
      const focusedAndSearched=graph.nodes.filter(visible).map((n)=>n.id);
      filter=''; focusSet=null;
      JSON.stringify({all,focused,focusedAndSearched,restored:graph.nodes.filter(visible).map((n)=>n.id)})`,
      context,
    ),
  );
  assert.deepEqual(out.all, ["a", "b", "c", "d"]);
  assert.deepEqual(out.focused, ["a", "b", "c"], "d is two hops away");
  assert.deepEqual(out.focusedAndSearched, ["b"], "search still narrows a focused map");
  assert.deepEqual(out.restored, ["a", "b", "c", "d"]);
});
