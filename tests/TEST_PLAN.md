# Source-map upgrade verification

Owner: Brian Gorzelic / bgorzelic. Date: 2026-12-06. Local only.

The earlier reported TEST_PLAN.md / STARTER_SUITES.md were not present in this checkout. This is the
locally authored plan for the approved TypeScript/layout slice, not a claim to reproduce those files.
The current local implementation also includes decision lenses, advisory scopes, frozen-snapshot MCP
tools and the miniature city. Their executable gates are listed below; none implies a published release.

| Gate | Executable evidence |
| --- | --- |
| TS files included and classified | test_explorer_typescript.TypeScriptMap |
| AST import/re-export source lines; TSX; comments do not invent edges | Same suite, actual compiler |
| NodeNext relative resolution; ambiguity stays unresolved | Same suite |
| No target execution; exclusions and symlinks preserved | Same suite |
| Parser unavailable/failed and source omissions visible in manifest | Same suite |
| Flat axes ignore height/yaw; uneven districts do not overlap; initial bounds fit | tests/test_map_geometry.cjs, also invoked by test_explorer_geometry.py |
| Real intelligence search/inspector, visible warning, flat keyboard stability | Local browser-proof.json and screenshots under the timestamped audit directory |
| Existing application behavior | python3 -m unittest -v |
| Visible-only city framing, parent-folder neighborhoods, selected/all/none connections | tests/test_city.cjs |
| Deduplicated direct blast radius, unknown analysis, Git status, advisory scope rules | test_explorer_decisions.py |
| Frozen MCP snapshot, strict inputs, stale pins, bounded traversal, sanitized errors | test_explorer_mcp.py |
| Spooky chat-engine selection, folder neighborhoods, connections, lenses, clipboard/fallback | tests/test_decision_browser.mjs |
| Map above the fold at 1440x900, compact status bar, hover/focus option hint, inspector summary and order, 1-hop focus, `[` `]` stepping, `B`/double-click blast radius | tests/test_ux_browser.mjs |

The 2026-12-06 miniature-city browser run used the actual local Spooky frozen map with 411
`intelligence/src` files and 1,062 internal declarations in that filtered view. The same snapshot's
chat-engine had 14 direct importers, 26 dependencies and three direct test importers in that run; a map
rebuilt after mock and dynamic-import evidence was added reports 15, 26, one direct test importer and
eight mocking tests, under a different (version 2) digest. No target
service tests or runtime behavior were verified. Evidence logs/screenshots are outside the repository
under `/Users/bgorzelic/dev/audits/2026-12-06T211128Z-repohunter-visual/`.

Executable browser gate: `tests/test_explorer_browser.mjs`. Set REPOHUNTER_TEST_URL to a running local
Spooky map and REPOHUNTER_PLAYWRIGHT to an installed playwright-core/index.mjs. It checks AST inspector
navigation, visible warnings, actual projection axes, unchanged Flat canvas after ArrowRight, mobile
overflow and page errors. Requests outside the loopback preview origin are aborted. Optional
REPOHUNTER_SCREENSHOTS writes screenshots outside the repository. No dependencies install themselves.

Set REPOHUNTER_TYPESCRIPT to a trusted installed `typescript/lib/typescript.js` when tsc is unavailable
or broken. Compiler-dependent tests skip explicitly without a working compiler; a skip is not proof of
TypeScript support. Browser snapshots are source evidence, not runtime-service or test-coverage proof.

CI runs `tests/test_ux_browser.mjs` and `tests/test_guide_browser.mjs` on every pull request against this
repository's own map (job `explorer browser suites`), and fails if either skips. `tests/test_decision_browser.mjs`
and `tests/test_explorer_browser.mjs` assert on files of the private Spooky checkout, so they remain local-only.
