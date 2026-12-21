// Iterative Tarjan traversal keeps large dependency groups off the JS call stack.
function diligenceMetrics(graph) {
  const AST = new Set(["python-ast", "typescript-ast"]);
  const ROLES = new Set(["engine", "interface", "tools"]);
  const byCodeUnit = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  const rawNodes = graph && Array.isArray(graph.nodes) ? graph.nodes : [];
  const rawEdges = graph && Array.isArray(graph.edges) ? graph.edges : [];
  const nodeMap = new Map();
  for (const node of rawNodes) {
    if (
      node &&
      typeof node === "object" &&
      typeof node.id === "string" &&
      node.id &&
      !nodeMap.has(node.id)
    ) {
      nodeMap.set(node.id, node);
    }
  }

  let analyzed = 0;
  const reviewGaps = [];
  for (const [id, n] of nodeMap) {
    const isAst = AST.has(n.analysis);
    if (isAst) analyzed += 1;
    const d = n.decisions;
    if (
      isAst &&
      ROLES.has(n.role) &&
      typeof n.lines === "number" &&
      Number.isFinite(n.lines) &&
      n.lines > 100 &&
      d &&
      typeof d === "object" &&
      d.analysis_known === true &&
      Array.isArray(d.direct_tests) &&
      d.direct_tests.length === 0
    )
      reviewGaps.push(id);
  }
  reviewGaps.sort(byCodeUnit);

  const adj = new Map();
  const importers = new Map();
  let declarations = 0;
  let connections = 0;
  for (const e of rawEdges) {
    if (!e || typeof e !== "object" || e.kind === "mock") continue;
    const { source, target } = e;
    if (source === target || !nodeMap.has(source) || !nodeMap.has(target))
      continue;
    declarations += 1;
    let targets = adj.get(source);
    if (!targets) adj.set(source, (targets = new Set()));
    if (!targets.has(target)) {
      targets.add(target);
      connections += 1;
      importers.set(target, (importers.get(target) || 0) + 1);
    }
  }

  const hubs = Array.from(importers, ([path, count]) => ({
    path,
    importers: count,
  }))
    .sort((a, b) => b.importers - a.importers || byCodeUnit(a.path, b.path))
    .slice(0, 5);

  const indices = new Map();
  const lowlinks = new Map();
  const onStack = new Set();
  const stack = [];
  const frames = [];
  const cycles = [];
  let nextIndex = 0;

  const push = (u, list) => {
    indices.set(u, nextIndex);
    lowlinks.set(u, nextIndex++);
    stack.push(u);
    onStack.add(u);
    frames.push({ u, list, i: 0 });
  };

  for (const [start, startTargets] of adj) {
    if (indices.has(start)) continue;
    push(start, Array.from(startTargets));
    while (frames.length > 0) {
      const f = frames[frames.length - 1];
      if (f.i < f.list.length) {
        const w = f.list[f.i++];
        const wTargets = adj.get(w);
        if (!wTargets) continue;
        if (!indices.has(w)) push(w, Array.from(wTargets));
        else if (onStack.has(w)) {
          const wi = indices.get(w);
          if (wi < lowlinks.get(f.u)) lowlinks.set(f.u, wi);
        }
        continue;
      }
      frames.pop();
      if (frames.length > 0) {
        const parent = frames[frames.length - 1].u;
        const cLow = lowlinks.get(f.u);
        if (cLow < lowlinks.get(parent)) lowlinks.set(parent, cLow);
      }
      if (lowlinks.get(f.u) === indices.get(f.u)) {
        const group = [];
        let m;
        do {
          m = stack.pop();
          onStack.delete(m);
          group.push(m);
        } while (m !== f.u);
        if (group.length > 1) cycles.push(group.sort(byCodeUnit));
      }
    }
  }
  cycles.sort((a, b) => byCodeUnit(a[0], b[0]));

  return {
    files: nodeMap.size,
    analyzed,
    connections,
    declarations,
    hubs,
    cycles,
    reviewGaps,
  };
}
