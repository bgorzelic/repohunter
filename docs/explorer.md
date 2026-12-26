# Repository anatomy: the local 3-D explorer

Owner: Brian Gorzelic / bgorzelic. [Public demo](https://repohunter.dev/explorer/).
Release guide for v0.13.1, 2026-12-22. Requires Python 3.9+, Git, and a browser with Canvas 2D.

## Code due diligence

[Open the demo](https://repohunter.dev/explorer/#diligence). Select **Due diligence** in any current explorer or create an offline interactive file directly.

```sh
repohunter diligence --repo . --reuse -o review.html
repohunter diligence --github bgorzelic/repohunter -o public.html
```

Use one source and a new .html path. The public option downloads a temporary shallow clone. Local analysis uses working files, including tracked edits. For an existing snapshot, run `repohunter report map.json --format html -o map.html`, then choose **Due diligence**. Older maps can lack license or test evidence.

- **Executive brief** identifies the most widely imported file and where to start review. Planned and deferred actions from Improvements appear when you reopen the brief in the same session.
- **License evidence** checks included tracked source files for comment-style SPDX identifiers in the first 40 lines. Complex or unknown identifiers stay unresolved. Text cues in a root LICENSE or LICENSE.md can suggest MIT, Apache-2.0 or BSD-3-Clause. Read the complete terms, dependencies and notices independently. Modified terms and unconventional headers can be missed.
- **Origin** summarizes declarations from scanned commits. Markers cannot establish who wrote a line. Load another map in Compare before opening the report to see identical nonempty files. Use --reuse on both maps for candidate partial matches. Shared templates can match, and direction is unknown.
- **Developer evidence** counts unique directed file pairs separately from resolved source-to-target references. One statement can create several references. Unresolved import records cover JS/TS. Python separately records the first top-level name for import statements with no local match, including standard library imports. Self and mock edges are excluded. Each cyclic group is a strongly connected component with at least two files. The test review lists parsed engine, tooling and interface files over 100 lines with known analysis and no direct test imports. Indirect tests can exist. Run the tests to determine actual coverage.
- **Private HTML** saves a script-free HTML brief including comparison paths and current decisions. Print to PDF from the browser. Review all exports before sharing. The interactive file also contains the map, including paths, hashes and identifiers. No source bodies are embedded.

### Prepare a buyer brief

Open **Due diligence → Buyer brief** in a current viewer. Select at least one category. Read the complete preview, including the disclosure limits, approve it and choose **Download buyer brief**. Changing a selection clears approval. Cancel or press Escape to leave without downloading. Open the downloaded file separately to print it. The interactive map, private HTML and original print view contain private evidence.

The script-free file describes only the current map. It always includes preparation and scan dates in UTC, the reported scanner version and working tree state, known gaps, withheld categories and evidence limits. Missing or unmatched version metadata is shown as unknown. Dates and status come from the snapshot and cannot verify its freshness. A stale or unsigned file can be altered. Ask the seller to show a current scan and demonstrate the behavior.

Optional categories are mapped files, cyclic groups and the test review count defined above. Counts are grouped into under 5 (including zero), 5–19, 20–99, 100–499 and 500+. Unknown means insufficient evidence. No repository identifiers, file paths, source, comparison data, custom labels, individual results, raw graphs or interactive scripts are included. Even ranges can be identifying. The download stays local until you share it and any recipient can keep a copy.

## Private workflows

- Start at [Private lookup](https://repohunter.dev/r#private). A name in a public report URL reaches the host. The private form sends the name and a short-lived, single-repository token directly to GitHub. Read-only [Metadata](https://docs.github.com/en/rest/repos/repos#get-a-repository) is sufficient. The field clears on submit. GitHub can require organization approval. No source files are requested. Public popularity is a poor proxy for private adoption.
- For offline source analysis install RepoHunter, then run `repohunter diligence --repo . -o review.html` from the checkout. Use a new filename. Package installation can contact the registry. A full checkout with all history gives the most useful signal. Use the existing trusted compiler setup for TypeScript and JavaScript.
- Use **Compare map** or add `--compare previous.json` to embed another map exported by **Export evidence**. Differences are open minus comparison. A dash indicates an unavailable measure. File changes reflect path and hash, and parser differences can shift counts. For different projects compare scope before drawing conclusions.
- Choose **Customize** to credit the team and name the audience, or pass `--prepared-by` and `--prepared-for`. These labels are user supplied. Download the brief or print after applying. Interactive reports include both maps and can expose paths, symbols and hashes.
- For dependency evidence, pass `--audit audit.json` with existing npm audit v2 or pip-audit JSON up to 10 MB. The report stores aggregate package counts and the supplied file digest. It cannot attest to the scanner, audit date, lockfile or revision. Check these separately. Missing evidence never implies a clean scan.
- The maintenance panel uses the latest author timestamp among the first 100 Git log entries. Largest commit share groups lowercased author addresses after recognized bots are excluded. It is hidden for shallow histories and samples under five. No identities are exported. Squashing, bots, shared addresses and incomplete history limit interpretation. Ask for a handover demonstration before relying on a continuity claim.
- Generate a new SVG with `repohunter badge --repo . -o badge.svg`. The denominator is all mapped files, including structure-only files. The numerator counts Python and JS/TS files parsed for imports. The optional [workflow](../examples/private-badge.yml) belongs in a private repository under `.github/workflows/`. It checks out main, generates the SVG in a temporary directory, and commits only `.github/repohunter-badge.svg` using the workflow token. It needs contents write and an allowed push. If branch protection prevents this, commit the file through your normal PR. Reference it with `![RepoHunter](./.github/repohunter-badge.svg)` in the root README. The displayed SHA refers to the analyzed revision before the badge commit.

## Run RepoHunter on itself

From a source checkout:

```sh
python3 repohunter.py explore
```

With no arguments it maps the current directory, serves on `http://127.0.0.1:8768` (or any free
loopback port if that one is busy) and opens your browser when run from a terminal. Add `--no-open`
to skip the browser, `--port N` to insist on a port (it fails rather than falling back), and
`--repo PATH` to map another checkout. `python3 -m repohunter_explorer` is equivalent.
The installed `repohunter explore` command works when the updated package has been installed.

## Explore a public GitHub project

```sh
repohunter explore --github https://github.com/bgorzelic/repohunter
```

You can also enter `--github owner/repo`. For a public gitlab.com project, use
`--gitlab group/project` or the project URL; subgroups work. The homepage generates the GitHub command from the
repository box. Run it on your computer. Git downloads the default branch anonymously into a temporary
directory and removes the checkout after mapping. Large repositories may still use significant
disk space. The clone times out after two minutes. Submodules, earlier history and repository-local
compilers are unavailable in this mode. Use a full local checkout for history and private projects.

## Compare snapshots

Choose **More** → **Export evidence** in the full explorer. After a change, restart the explorer and choose
the earlier JSON under **Compare snapshots or repositories**. The comparison runs in the browser
and accepts map v1 exports up to 50 MB. Select an added or changed path to inspect the open file.
Paths match by name and bytes by SHA-256. A rename can appear as a removal and an addition.
Missing hashes are skipped. Differences in indexing scope can also change the path list.
The display limits each group to 500 paths. Exported paths and identifiers may be sensitive.

### Visual differences between two maps

```sh
repohunter report current.json --format html --compare earlier.json -o changes.html
```

The report embeds both maps and opens in **Changes between maps**. The same view is available
after loading an earlier JSON file in the explorer. Teal marks added paths and amber marks files
with changed bytes. Removed paths appear in the list. The working-tree view still shows Git
status at scan time. Review both maps for sensitive filenames and metadata before sharing.

The comparison runs the current recommendation rules on both maps. Select a current path to
inspect its connections, even if only a test file changed. **No longer flagged** describes the
signal, not a verified fix. **Signal changed** means another rule now takes priority for that path.
**Check manually** marks missing paths, hashes, analysis or differing repository names or analyzers.
A direct test import alone cannot establish coverage.

### Share an offline map and check for shared code

```sh
repohunter explore --repo ./project-a --reuse --json > a.json
repohunter explore --repo ./project-b --reuse --json > b.json
repohunter report a.json --format html -o review.html
```

Open the HTML file directly. The report includes the viewer and the first map.
Choose `b.json` under **Compare snapshots or repositories**, then **Show shared code on map**.
Teal marks an identical nonempty SHA-256 even if the path differs. Amber marks a
possible partial match. Select a building to see a counterpart. The inspector shows
one path for an exact match and the strongest observed counterpart for a partial match.
Exported hashes are supplied evidence. The browser cannot authenticate them.

Exact comparisons work on existing maps. Optional `--reuse` samples tracked, included
source files. It normalizes whitespace and skips common comments and trivial lines.
It retains up to 256 distinct SHA-256 values for overlapping five-line windows per file,
using the first 262,144 characters and 10,000 lines. The map stops adding samples at
16 MB of input or after reaching 150,000 hashes. Both maps need the same method.
Three shared windows flag a candidate. Windows appearing in more than 16 comparison
files are ignored. A template or library can match. These results establish neither
originality nor copying direction, authorship or license. Changes can escape detection.
Only share a map or report after reviewing paths, metadata and hashes. Partial hashes
can reveal the presence of known code. No comparison file is uploaded by the viewer.

## Enable script imports

TypeScript/JavaScript connections need Node and the TypeScript JavaScript API.
Some native `tsc` installations omit `lib/typescript.js`. Install a compatible copy once
outside your checkout without changing your global compiler.

```sh
npm install --prefix ~/.repohunter/typescript --ignore-scripts typescript@5.9.3
```

The explorer checks `REPOHUNTER_TYPESCRIPT` first. An explicit missing path disables parsing.
Otherwise it checks the compiler beside `tsc` and then the dedicated installation above.
If none is installed but the repo has its own `node_modules/typescript` (searched three folders deep),
the explorer says so and does not run it: that compiler is code from the repository being mapped.
Pass `--trust-repo-typescript` to use it anyway.

Reading a checkout runs git, and a repository's own config can name commands git would run
(fsmonitor, hooks, external diff, clean/smudge/process filters). The explorer switches off the first
four and refuses to map a repository whose local or worktree config (including included files)
defines a filter or diff textconv/command driver (blame runs textconv) or `gpg.*.program` (signature checks run it), with a message naming the entry. Filters from your own global or system
config, such as git-lfs, are allowed.
The viewer and Python analysis need no Node runtime, CDN, third-party renderer, API credential, model,
telemetry or internet access. TypeScript/JavaScript AST analysis optionally uses an already installed
Node runtime and TypeScript compiler. No packages are installed automatically. The server reads the
snapshot once at startup; restart it to refresh after source changes.
Stop it with Ctrl-C. It binds only to loopback and exposes no repository-file reader or write API.

## Start here: an explanation for project owners

Choose **Explain this map**. The guide uses the repository currently loaded—not a fixed list of
RepoHunter files. It explains the picture, then selects existing documentation, main-code,
interface and test files when available. Back/Next, Finish, Close and Escape work with keyboard
focus. The panel opens above the map, and the guide remains available when mobile options are
collapsed. Closing restores the previous search, selection and display settings. Empty snapshots
still get an explanation without invented files.

Each building is a file, not an application screen. A taller building has more lines, not better
code. A line means one file names another in its source; it is not recorded live activity. The map
helps owners locate connected parts and ask a developer what to inspect before a change. It does
not explain the complete product, determine its architecture, judge code quality or certify it for
adoption. Those need a separate verified inspection. The new guide must not be marketed as that report.

**Which files?** filters categories. **What do you want to see?** controls highlights: grouped files
(technical name: File roles), connected files (Blast radius), changed files (Working-tree diff), or
files to review for testing (Untested hotspots). **Draw linking lines** controls only the lines.
Each control has a linked explanation. The larger-file option is a review prompt, not proof of
missing tests. Detailed parser limitations and provenance remain in **Technical evidence**, closed
by default; the main warning still states that the picture is partial and names missing code types.

## Review the most connected files

Use the role inventory above the map to filter the included files. In the file
list, sort by direct importers, direct dependencies, or physical lines. Import
counts are distinct files in the observed static graph, and files without AST
analysis display “Not analyzed” in the import-based sorts.

## What the view means

- Each building is one included file; eligible untracked paths are metadata-only and explicitly
  labelled not inspected. For inspected files, height is a bounded square-root scaling of physical line
  count, not a measure of complexity, quality, risk, value, or test coverage.
- Groups classify files by path/extension into engine, tests, interface, documentation, tools, and
  configuration. These are presentation categories, not architectural facts inferred by a model.
- Connections are observed internal Python `import` / `from` declarations found by `ast.parse`, or
  TypeScript/JavaScript import and re-export declarations from the local compiler AST, with
  a file and line reference. Imports inside conditional blocks/functions remain declarations, not
  evidence that they ran. The map does not infer call graphs, live traffic, or coverage.
- The inspector lists top-level definitions and direct class methods with source line numbers.
  It does not transmit source bodies. Source references identify locations in your local checkout.
- The inspector opens with a one-line count (imported by N files, imports M files, K direct test files)
  and a **Focus 1-hop neighborhood** toggle that shows only the selection and its direct neighbors.
  Filters still apply on top; following a connection out of the neighborhood re-centers it.
  Git XY and the source fingerprint sit below the connections, and the Agent Scope / Worktree Brief
  buttons sit under the inspector. The map comes first on the page: the header holds
  **Due diligence** and a **More** menu (Workbench, Improvements, Export evidence), and the
  partial-map warning, **Inspect gaps** and snapshot details sit below the map. File, color and
  line settings start closed under **More options**; option explanations appear on hover or focus.
- The MCP module contains its own scoring functions; the graph does not invent an import from it
  to the CLI. The walkthrough describes source inspection, not a recorded execution of RepoHunter.

Drag to orbit, scroll or use the buttons to zoom, and reset the camera at any time. A released drag
glides to a stop. **Orbit** turns the map steadily until you choose **Stop** or touch the map; with
reduced motion it becomes **Turn** and makes one step. Keyboard arrows
orbit, plus/minus zoom, and Home resets when the canvas is focused. `[` and `]` step through the visible files (wrapping), and `B`
or a double-click on a building toggles the Blast radius view for it. Flat map is an axis-aligned x/z
orthographic projection, ignores height and cannot be rotated. Districts grow with their file counts;
initial/reset framing fits the visible layout. Search and role changes repack visible files and reset
zoom, so a filtered district does not stay stranded in the bounds of the full repository.
Parent-folder neighborhoods separate files within each district; these are literal folder groupings,
not inferred subsystems. Overview labels favor larger neighborhoods (at most 12 on wide maps, five on
narrow maps), fall back to leaf folder names, and suppress collisions. The selected file and district
labels take precedence. Search and the file list retain every included folder/file, whether labelled
on the canvas or not. Labels and selected connection overlays draw above buildings for legibility;
arcs are evidence overlays, not physical cables with real-world occlusion. Walls paint far-to-near,
with darker/lighter sides retained in every lens. This is a Canvas painter, not a depth-buffered model.
Building floor ticks are presentation aids, not measured functions, execution or architectural layers.
Only the selected building gets a floating file label.
The searchable native-button file list provides equivalent selection without operating the canvas.
Search and role filters apply to both views. Select an import neighbor to follow the evidence.
Export evidence downloads the same JSON manifest rendered by the viewer.

### Readable connections and decision lenses

**Connections** defaults to **Selected file**. Only declarations touching the selection and with both
endpoints visible are drawn. The caption reports the count of distinct selected neighbors outside
the filter, so hidden connections are not mistaken for missing evidence. **All declarations** draws all visible declarations; **Hide connections**
removes arcs without removing evidence. The declaration count refers to the visible graph, not how many
arcs the chosen connection mode draws. Filtering can hide neighbors; inspect their complete direct lists
in the inspector or clear filters. Changing the lens does not broaden file access.
The caption reports selected-file neighbors outside the current filter in every connection mode, and
says when the selected file itself is filtered out. Labels whose anchor leaves the canvas are hidden.

- **File roles:** presentation grouping and role colors.
- **Blast radius:** selected file, amber direct importers, cyan direct dependencies, violet both;
  unrelated buildings recede. This is one-hop static evidence, not runtime callers or transitive impact.
- **Working-tree diff:** changed files and their direct importers. Raw Git XY is retained; staged and
  unstaged changes are summarized as Modified. Eligible untracked paths are metadata-only; deleted paths
  remain excluded. A clean snapshot legitimately has no changed buildings.
- **Untested hotspots:** known-AST Engine/Interface/Tools files with at least one incoming import and
  no incoming test-role import. Unknown analysis stays unknown. This does not establish test coverage.
  A test counts as a direct test only if it has a runtime-visible import of the file and declares no
  `vi.mock`/`jest.mock` for it. Tests that mock the file are listed separately in the inspector; a mock
  may be partial, so read the test before relying on either list.
- **AI markers in Git history:** per-file line counts from `git blame -w -M` of the working copy (honoring
  `.git-blame-ignore-revs`), joined to commit metadata. A commit is *AI-marked* when its author,
  `Co-authored-by:` or `Generated with` line names a known AI tool (see `AI_MARKER`). Lines are `ai`
  (marked commit), `human` (commit before the repo's first marker), `unmarked` (no marker, but made after
  markers began, so not proven human), `bot` or `unknown` (uncommitted, shallow-clone boundary, beyond
  the 50,000-commit cap). Purple: at least half of attributed lines AI-marked; amber: some; slate:
  unmarked after markers began; blue: no AI marker in earlier history; gray: no evidence. The inspector also shows
  self-reported tool and model labels from allowlisted Git trailers, such as
  `AI-Tool: Codex`, `AI-Model: gpt-4o` and versioned Claude co-author labels.
  `Human-Reviewed: yes` declares human involvement only. Conflicting labels are flagged.
  Counts in the inspector refer to commits associated with surviving lines. Repository counts
  cover scanned history. Raw identities and commit messages are excluded from these fields.
  No marker proves which model wrote a line. The legacy `human` field refers to timing.
  The view can undercount (AI code committed without a marker)
  and overcount (a marked commit may contain human edits). Blame is capped at 60 seconds (remaining
  files get no evidence).
- **Large files** checkbox: known-AST Engine/Interface/Tools files over 100 physical lines and without
  a direct test import, regardless of incoming imports. It temporarily overrides and disables the lens.

**Inspect gaps** groups recorded excluded paths by actual exclusion reason. It cannot enumerate ignored
files, automatically include new folders, or certify that the remaining map contains no secrets.

### Copy Agent Scope and Export Worktree Brief

Both exports bind the selected file and direct neighbors to the loaded snapshot and observed hashes.
For an analyzed, hashed selection, exact writable paths are the selection plus hashed direct test
importers. Other direct neighbors are read-only. The explicit exception order precedes a deny-all
fallback. Unknown or unread selections receive no automatic writable paths.
Tests that mock the selection or import only its types are read-only neighbors, never writable and
never part of the suggested test command. Literal `import("…")` callers count as importers and are
labelled dynamic; declaration-level `import type` / `export type` rows are labelled type-only. Literal `require("…")` calls are labelled `require`; computed imports and computed `require()` stay unmapped.

These are **advisory documents**, not a sandbox, agent permission configuration, or authority to edit.
The brief does not create a branch/worktree or execute anything. Revalidate HEAD, snapshot identity and
file hashes before acting; review aliases, dynamic imports and unsupported wiring separately. Clipboard
failure leaves a visible textarea for manual copying. Paths and identifiers can themselves be sensitive.

Search and the 3-D / Flat switch stay outside the collapsible **More options · files, colors and
lines** section. Open that section for role filters, lenses, connections and additional controls.
The language/evidence warning remains visible. Zoom controls use at least 44px targets and sit below
the caption. Scope and brief buttons sit side-by-side in the inspector.

Test suggestions are emitted only when the mapper observed a supported `vitest run` package script
and direct test imports in that package. Suggested argv is not executed or represented as having passed.

### Verify a change against a saved scope

A copied scope is advisory until something checks it. Save the JSON from **Copy Agent Scope** to a
file, then after the agent has worked:

```
repohunter verify-scope --scope agent_scope.json
```

It compares the working tree with the commit the scope was built at and reports two separate things:

- **Outside scope:** a changed, added, deleted or untracked path that is not an exact `allowed_paths`
  entry. Read-only neighbors are named as such. A rename counts as deleting one path and adding another.
- **Stale scope:** a recorded `evidence_hashes` entry no longer matches the committed content where the
  change starts, so the code moved before the agent began. Changed hashes on allowed paths are expected
  and are not staleness. A scope built from a working tree with uncommitted changes, or an entry with
  no recorded hash, is listed as not verifiable instead.

Exit code 0 means in scope and current, 1 means outside scope or stale, 2 means it could not be
verified (malformed scope, unknown commit, unreadable checkout). `--json` prints a
`repohunter.scope-verification.v1` report. Use `--base REF` when the change is based on a different
commit, and `--base REF --head REF` to compare two commits without reading the working tree; the diff
starts at their merge-base, so later changes on the base branch are not blamed on the change.

In CI, a pull request must not be able to edit its own gate. Commit the scope on the base branch and
use the bundled action, which reads the scope from the base commit:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- uses: bgorzelic/repohunter/actions/verify-scope@main
  with:
    scope: agent_scope.json
```

Submodule pointer changes count as changed paths. Working-tree mode cannot see files that Git ignores;
it flags an untracked `.gitignore` and reports how many ignored paths it skipped. The commit comparison
is the gate, because an ignored file only reaches a commit once it is tracked.

This checks which paths changed, not what the change does: a pass is not a review, and it is not a
sandbox. It reads Git objects only and runs no repository code.

### Example: Spooky's intelligence service

From the RepoHunter source checkout, using Spooky's already-installed trusted compiler:

```sh
REPOHUNTER_TYPESCRIPT=/Users/bgorzelic/dev/projects/spookyjuice.ai/intelligence/node_modules/typescript/lib/typescript.js \
  python3 -m repohunter_explorer --repo /Users/bgorzelic/dev/projects/spookyjuice.ai --port 8770
```

Open `http://127.0.0.1:8770/`, search `intelligence/src`, and select `chat-engine.ts` from the file list.
Choose Blast radius and leave Connections on Selected file. Switch to Flat map to compare grouping
without perspective. This command inspects source; it does not start Spooky's intelligence application.
The path is machine-specific and requires that compiler already to exist; nothing installs itself.

The December 6 local demonstration uses a frozen Spooky snapshot at HEAD `8feb183fd`. Rebuilt with
digest version 2, its map digest prefix is `f451f3630`. In that snapshot, chat-engine has 15 direct
importers (one a literal dynamic import), 26 direct dependencies, one direct test importer and eight
tests that mock it. A map built before mock and dynamic-import evidence existed reports 14, 26 and
three for the same HEAD; it carries the version 1 digest prefix `0a3022e79`, so a pin taken from the
rebuilt map is rejected against it. Those are dated observations, not permanent facts about the
repository, and the digest prefix changes whenever the explorer's own parser code changes.

## Evidence and exclusions

The manifest records HEAD, per-file SHA-256, a deterministic map digest, its `digest_version`,
observation time, and whether included files differ from HEAD. It reads the working tree, not a Git
commit archive: a dirty map must not be presented as the exact published commit. Hashes identify bytes;
they are not signatures or safety certificates. The snapshot is not transactionally locked against
concurrent writers; generate it when the checkout is stable for a recorded demonstration.

Digest version 2 covers each included file's path, content hash and analysis status, every edge (kind,
line, evidence and type-only flag), the TypeScript compiler version and a hash of the explorer's own
parser sources, in sorted order. Observation time and Git status are left out, so the same evidence
gives the same digest. The decision rules are not covered: each process applies its own when it loads a map.

By default the mapper inspects allowlisted UTF-8 files in the Git index. Before the feature is committed,
its explicitly named new explorer files/tests/docs are also included so it can map itself. Other ignored
files are never ingested. Eligible untracked paths may appear with status and path only: their bodies
are not read, their hashes are absent and their line counts are unknown. Private/configuration filename patterns, generated/runtime
directories, symlinks, binaries, files above 512 KB, and files beyond the 2,000-file cap are excluded.
Excluded paths/reasons are recorded. This scope is conservative, not a general secret detector: even
paths or identifiers may be sensitive. Review the manifest before sharing or publishing it.

HTML/CSS/shell/docs appear as structural nodes only. Dynamic imports, aliases resolved at runtime,
package search-path overrides other than `baseUrl`/`paths`, external packages, and unsupported languages are not analyzed.
Unresolved module names are metadata, not verified installed dependencies. Parse errors are
explicit and produce no import evidence for that file. No repository code is imported or executed.

### TypeScript and JavaScript

Includes `.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`. The optional Node helper receives
only already-filtered text over stdin. It calls the TypeScript compiler's syntax parser, never loads
project tsconfig/plugins or target application modules, and returns identifiers and declarations only.
See [Enable script imports](#enable-script-imports) for discovery order. To specify the compiler explicitly, run

```sh
REPOHUNTER_TYPESCRIPT=/absolute/path/to/typescript/lib/typescript.js \
  python3 -m repohunter_explorer --repo /absolute/path/to/project --port 8770
```

If a native TypeScript 7 installation lacks `lib/typescript.js`, use the
[dedicated compiler setup](#enable-script-imports). The map warning and
`scope.typescript_status` report compiler problems and suggest the setup command when the JS API is missing.
They omit local file paths.
`scope.script_budget_skipped` counts files beyond the aggregate script input budget.
Reinstalling TypeScript cannot recover files beyond that limit.

This path is executable tooling: choose a compiler installation you trust, not a file from an unknown
repository. Node and compiler packages must already be installed; no network or model is used.
The helper has a 30-second timeout and 16 MB aggregate source-input budget. Without a working parser,
script nodes still appear as structure-only and the warning explains the gap.

Resolution only links unambiguous included paths, including NodeNext `.js` → `.ts`/`.tsx`,
`.mjs` → `.mts`, `.cjs` → `.cts`, extensionless and directory-index candidates. Ambiguous paths remain
unresolved rather than guessing compiler precedence. Besides relative paths, aliases resolve through
`compilerOptions.baseUrl` and `compilerOptions.paths` of the nearest tracked `tsconfig.json` or
`jsconfig.json` (a `tsconfig.json` wins over `jsconfig.json` in the same folder). The config is read
as plain data: comments and trailing commas are tolerated, nothing is executed, and plugins are
ignored. A relative `extends` is followed only when its target is a tracked, non-symlink file inside
the repository; package `extends`, project references, `package.json` `imports`/`exports` and
node_modules are not loaded. Exact aliases take priority over wildcard patterns. The longest matching prefix wins.
Targets are tried in order. The first matching target must point to exactly one included file.
When no pattern matches, the resolver checks `baseUrl`. Config inheritance is bounded to 10
levels and 64 distinct configs per root.
The explorer shows literal CommonJS calls as `require` edges. It skips these calls in files
that declare their own `require` binding and skips computed `require()` or `import()` targets. Re-export arcs are labelled separately; type-only imports are static declarations, not
runtime usage.

Manifest additions: `scope` records omitted source-type counts, structural files, parse failures,
script-parser gaps, compiler version, unresolved-relative and unresolved-alias counts and `alias_configs`
(configs in use, unreadable configs, `extends` not followed); `unresolved_imports` records
source/specifier/line/reason, where an alias reason is `alias-target-not-included` (a `paths` pattern
matched but no included file) or `alias-ambiguous` (several included files matched). The warning above the controls displays these limits even on filtered
views. Counts concern indexed scope plus eligible untracked metadata: ignored files are not inventoried. Exclusion
does not necessarily mean missing language support; privacy, symlink and size rules also apply.

## Prepare a static demo without publishing

```sh
python3 -m repohunter_explorer --repo . --export /absolute/path/to/new-demo-directory
```

The command refuses an existing directory. It writes the viewer assets, `api/map.json` (plus a legacy
`api/map` alias), and a Cloudflare-style
`_headers` file. This is an immutable evidence demo, not a public repository-scanning service. All URLs
are relative and same-origin, allowing subdirectory hosting. The JSON extension supplies a portable
MIME type even when the host does not apply `_headers`. For a local static smoke check:

```sh
python3 -m http.server 8769 --bind 127.0.0.1 --directory /absolute/path/to/new-demo-directory
```

Open `http://127.0.0.1:8769`. Python's static server does not apply `_headers`; it is only a local preview.
A real host must apply the bundled CSP/content-type rules and should use HTTPS. Review the exported
metadata and source snapshot before upload. Deploying, configuring a domain, or uploading artifacts
requires explicit approval. Rollback is replacing the published bundle with the prior reviewed bundle;
there is no database or runtime state in this demo. The existing root Dockerfile still serves MCP only.

The proposed Cloudflare Worker/D1/R2 email/video gate is separate, user-reported, and not verified or
deployed by this work. No email collection, consent storage, R2 upload, cookie, or resource creation was
added. Do not confuse fake-binding tests with real Cloudflare integration verification.

## Checks and troubleshooting

```sh
python3 -m unittest test_explorer -v
python3 -m unittest discover -v
node --check repohunter_explorer/static/app.js
git diff --check
```

Frontend geometry/lens/city regression tests need only Node:

```sh
node --test tests/test_map_geometry.cjs tests/test_decision_lenses.cjs tests/test_city.cjs
```

Opt-in real Chromium checks use an existing Playwright installation and a running Spooky map:

```sh
REPOHUNTER_TEST_URL=http://127.0.0.1:8770/ \
REPOHUNTER_PLAYWRIGHT=/absolute/path/to/playwright-core/index.mjs \
REPOHUNTER_SCREENSHOTS=/absolute/path/to/new-review-directory \
  node --test tests/test_explorer_browser.mjs tests/test_decision_browser.mjs tests/test_guide_browser.mjs
```

Set `CHROME` if Chromium is not at the macOS Google Chrome default path. Without opt-in environment
variables, browser tests skip; that is not browser verification. These tests block requests outside
the preview origin and check real AST selection, city neighborhoods, connection modes, all lenses,
scope clipboard/fallback, Flat axes, mobile overflow and browser errors.

### Local snapshot MCP mode

First export a reviewed map into a new directory, then start the stdio server against its manifest:

```sh
REPOHUNTER_SNAPSHOT=/absolute/path/to/new-demo-directory/api/map.json python3 repohunter_mcp.py
```

This mode exposes only `get_blast_radius`, `list_untested_buildings`, `get_snapshot_gaps` and
`export_worktree_brief`; it does not expose remote repository-evaluation tools or discover GitHub
credentials. The snapshot is loaded once, validated and normalized. Optional `expected_head` and
`expected_digest` reject mismatches with the loaded snapshot, not drift in a live checkout. Maps
without `digest_version` still load as version 1; every answer reports `map_hash_version` and warns
that a version 1 digest covers file bytes only. Blast
traversal supports bounded depths 1–3; the viewer lens remains direct-only. Errors are sanitized.
No MCP client configuration, agent permissions or A2A deployment is installed by starting this mode.
See `repohunter_mcp_schemas.json` for the tool schemas. A snapshot is not signed or inherently safe
to share; review it before exposing it even to another local agent.

- Cannot start: confirm Git can read the checkout and choose an unused loopback port.
- Empty map: inspect the JSON exclusions; do not loosen private-file exclusions without review.
- Missing connection: only supported static declarations and unambiguous included targets resolve.
- Browser cannot load map: use the HTTP URL, not `file://`, and check that the server is running.
- Stale evidence: stop/restart, then verify the new digest. Refreshing the browser alone does not rescan.
- No canvas support: the file list/inspector are the intended fallback; report rendering problems to
  the project owner. Cross-browser and assistive-technology validation remains incomplete.

For the first recorded demonstration, show the snapshot identity, select the MCP module, follow an
observed incoming import, inspect a test file without claiming coverage, and end at the explicit limits.

## Improvement workbench

[Open the interactive example](https://repohunter.dev/explorer/?workbench=demo). The sample store has four findings. Checkout reads pricing, so the proposed batch puts only one of them on an edit branch. Remove checkout to make pricing available. Use **Show on map** to trace a dependency.

### Prepare local work

1. Install RepoHunter 0.13.1 and use an authorized clean Git checkout with full history. Run `repohunter diligence --repo . -o ../baseline.html`. Open the file, choose **Back to map**, then **Workbench**. You can also open Workbench from `repohunter explore --repo .`.
2. Review the ranked findings, defer unsuitable tasks and inspect the permitted paths. **Suggest batch** picks up to four compatible tasks. Shared read-only paths are allowed. Overlapping edits and writes to another task’s read-only evidence are blocked. This checks declared paths only. Interactions through runtime behavior, generated files or unresolved imports can still conflict.
3. Choose a recipient label and read each assignment. Changing the batch clears approval. Approve preparation and save the private batch one directory above the original checkout. Save the displayed commands separately. Their SHA-256 pin checks the exact batch bytes. It does not establish who approved them. Keep the JSON, which contains paths, hashes and assignment text, under your control.
4. Run the two commands displayed by the browser from the original checkout. Replace PIN below with the original value. Use a new output directory outside the repository.

```sh
repohunter workbench --repo . --batch ../repohunter-batch.json --pin PIN --out ../workbench --prepare
repohunter workbench --repo . --batch ../repohunter-batch.json --pin PIN --out ../workbench --watch
```

Preparation rechecks the baseline, creates local branches and writes a private `task-N/assignment.md` beside each `task-N/checkout`. It never starts an agent. Review the assignment before sharing, grant edit access separately, and direct each contributor to the correct checkout. Worktrees share Git metadata, user permissions and the full tracked repository. They provide separate working directories, **no access control**. Use only trusted contributors. If setup fails partway, inspect any retained worktrees before retrying. RepoHunter does not delete branches or overwrite previous reports.

### Local agent control

On macOS or Linux, prepare the worktrees above. Keep the original checkout at the approved revision. Use a trusted clean project. After preparation, start the panel from the original checkout with the same PIN.

```sh
repohunter workbench --repo . --batch ../repohunter-batch.json --pin PIN --out ../workbench --control --agents ../agents.json
```

Omit `--agents ../agents.json` for tests only. The panel opens in your browser on 127.0.0.1. Use `--no-open` to print a private session link instead. Keep that link out of logs and chat. Refreshing clears access. Reopen the original private link or stop with Ctrl+C and start a new session. Closing the tab alone leaves the local process running.

**Connect an agent.** Create your own JSON file outside the repository and workbench. Replace the example paths with trusted executables you installed. Review the executable, any scripts and their settings before use. An example with two locally configured adapters follows.

```json
{
  "Claude": ["/opt/my-tools/claude-adapter"],
  "Local": ["/opt/my-tools/local-agent", "--read-stdin"]
}
```

Supported labels are Claude, Gemini, ChatGPT, Viktor, Codex and Local. Each is a user-supplied command, with arguments passed literally. A label supplies no account, integration or authentication. The executable must be an absolute path outside the checkout and workbench, free of symlinks. It receives the exact assignment on standard input and runs in the task checkout. It should read to EOF, restrict edits to the approved paths, leave a local commit for review and exit. An agent can also leave edits for you to inspect and commit manually. Keep credentials out of arguments and JSON. The agent inherits a minimal environment including HOME, a system PATH plus the executable directory and disabled Git terminal prompts. Configure any authorized account separately.

**Review access before each run.** A worktree shares the Git repository. Programs run as you and can read other files, use saved credentials, contact providers, incur costs or perform writes beyond the requested scope. RepoHunter does not upload your source. A connected provider may receive it. Review the project, hooks, agent settings and tests first. Use an isolated machine with restricted permissions for unfamiliar code. The panel itself has no merge or publish action.

1. Choose an agent in **Local runs**. Select **Review run**, check the assignment, working directory, command and commit, then **Approve and run**. The approval expires after two minutes and works once. Each task accepts one run at a time. Different tasks can run concurrently. Select the file to see it on the baseline map.
2. **Cancel run** stops the local process group. Runs time out after five minutes. Detached processes or remote jobs may continue. Inspect the checkout and provider before retrying. Preserve partial edits and commit or set them aside yourself. Select another runner and review again to reassign. No retry happens automatically.
3. Check the diff yourself. **Completed** indicates an agent exited successfully and a changed commit passed static checks. Choose **Tests** and approve a second launch for Python unittest discovery from the task root. A clean changed commit in scope is required. Untracked or ignored files, lost direct test links and incomplete rescans block verification.
4. **Passed** requires a nonempty suite with no skipped tests, expected failures, failures or errors and the same clean revision before and after. Test counts come from the runner separately from console output. A supervisor that does not import the checkout lists the test methods in the committed `test*.py` files, and every listed test must report a pass. Tests it cannot confirm from source, such as classes built on a base imported from another module, leave the run **Incomplete**. The panel shows a pass as **reported passed**, without the green of a verified result: the tests run the repository's code, which can still fake a pass, and RepoHunter cannot tell a faked pass from a real one. The run record keeps `status: "passed"` with `self_reported: true`, so read both. This assumes trustworthy tests and tooling. A passing suite cannot establish coverage, correctness or improvement. The map stays at the baseline. Later checkout drift makes the displayed result stale.

   A Tests run ends with one verdict. When several apply, the one listed first wins:

   | Verdict | When |
   |---|---|
   | **Stale** | The commit changed during or after the run. |
   | **Error** | RepoHunter could not check the checkout or save the run record. |
   | **Invalid** | The supervisor left no result record, or its counts are impossible. |
   | **Failed** | A test failed or errored, an expected failure passed, a test file did not import, or the process exited nonzero. |
   | **Cancelled** / **Timeout** | The run was stopped. Its partial counts are not read. |
   | **No tests** | No test reported a result, whether or not the source lists any. |
   | **Incomplete** | A listed test never reported, or tests were skipped, expected to fail, or could not be confirmed from source. |
   | **Passed**, shown as **reported passed** | Every listed test reported a pass and nothing above applies. |

   The supervisor writes its counts only when it exits, so cancelling a run in progress always gives **Cancelled**, even if a test had already failed. A run that had already finished as **Failed** stays **Failed** if a cancel arrives late. Console output never decides a verdict; only its digest is recorded.

Each run produces a private `task-N/run-ID.json` (schema `repohunter.run.v2`) with its run ID, the verdict conditions that applied, timestamps, starting and resulting revision evidence, exit status, counts, command and executable digests, and a SHA-256 digest of up to the first MiB of combined output. The truncation flag reports the limit. Raw output, arguments and assignment text are omitted from this record. These editable records are separate from review receipts. The panel shows the latest attempt per task for this session. Review each commit and run combined integration tests before deciding whether to merge.

The [hosted example](https://repohunter.dev/explorer/?workbench=demo) uses fixed sample data. Choose **Try a simulated run**. No local execution service is contacted.

### Watch and review

Keep the original checkout clean and unchanged, with the same parser and scanner. The watcher samples each task branch about every five seconds. It checks visible clean commits against the approved base and writes a private HTML report in the task folder for an accepted revision. A rejected branch can be corrected independently. Stop with Ctrl+C. Omit both mode flags for a single observation. This compares the net diff and can miss intermediate or reverted changes. Existing HTML files are preserved without verifying their contents.

Run your own tests on the exact changed revision. In its report, save a private review receipt. **More → Workbench → Review history** opens up to 100 distinct local receipt files, 64 KiB each. Reloading clears the list. Current means the reported revision, analyzer and selected metrics match the map. Historical means the path exists at a different reported revision. Neither establishes ancestry, authenticates a test run or proves the code is fixed. Missing results, lost test links and persistent findings need follow-up. Review the combined diff and run integration tests before separately approving any merge or release.

## Run an improvement cycle

[Try the synthetic checkout](https://repohunter.dev/explorer/?cycle=demo). The discount test failed at exactly $100. A one-file change fixed that case. The test still reaches pricing through checkout, so the direct test count stays at zero.

1. Install RepoHunter 0.13.1. In a clean, authorized Git checkout run `repohunter diligence --repo . -o ../baseline.html`. Keep the same scanner and TypeScript parser throughout.
2. Open the offline report. Choose **Back to map** → **More** → **Improvements**, select a finding and open **Start an improvement cycle**. For another file use **AI task** in the inspector. Inspect the allowed paths before approving. The plan contains mapped filenames and evidence hashes. Keep it private one directory above the checkout. Save the displayed command separately, before editing. Its SHA-256 pin detects edits to those exact bytes. It cannot authenticate the author or protect a replaced command.
3. Make a change yourself or use **Prepare AI task** for a manual handoff. Review anything you share. The selected file and its original direct test files are the only editable paths. No code or task is sent automatically.
4. Commit, run relevant tests yourself on that commit, then run the saved command, for example `repohunter recheck --repo . --plan ../repohunter-cycle.json --pin ORIGINAL_SHA256 -o ../recheck.html`. Use a new output name. The scope check compares the net difference between the two commits. It cannot detect an intermediate edit that was reverted. The rescan needs history back to the baseline and a clean descendant. Renames, changes to the mapped file set, missing evidence, parser failures and increased exclusions or unresolved imports require investigation and a fresh plan. Existing unresolved imports can hide links.
5. Open the new HTML. Check the committed change boundary, original static signal and actual behavior separately. A disappearing link may mean a lost test. Record a pass or failure only with a test name or run ID you checked at the displayed commit. The optional private receipt records your observation. RepoHunter does not run tests, verify the reference or certify a fix. Treat editable reports as trusted only when you control their origin. Start again from the new map when ready.

## Improvements and AI assignments

1. Open **More** → **Improvements** in the header. Search by file or topic. Each suggestion explains a
   possible impact, the evidence behind it, a next step and an acceptance check.
   For a file with no direct test import, a possible indirect test can appear as test → caller → file.
   This is one deterministic lead from two observed value imports. The viewer ignores mock overrides,
   type-only links and loops within the chain. Follow the assertions and run the test to check behavior.
   The suggestion changes neither direct test counts nor allowed editing paths.
2. **Show on map** clears filters and focuses the file and its direct neighbors. **AI task** in
   the inspector also works for files with no automatic suggestion.
3. Choose **Plan fix** or **Defer**. Decisions use session storage per repository, commit and map
   digest. Reloading in the same tab restores them if storage is available. Use **Download plan**
   to retain decisions. Deferred items are labeled for reference. **Download report** includes
   every suggestion even when search filters the list.
4. **Prepare AI task** opens an editable goal and a preview. Build describes a scoped change,
   Review asks for a read-only check, and Explain requests a project-owner summary. The generated
   Markdown can be copied or saved. Save the original scope JSON separately before making changes.
   These controls do not contact any model, grant file access, run tests or apply patches.
5. Review paths, evidence and your goal before sharing. An assignment references files by path.
   Provide the matching source separately when needed. Recheck the snapshot and use
   [verify-scope](#verify-a-change-against-a-saved-scope) on an isolated change. Missing or empty
   write scope calls for a read-only response.

### How priorities work

The viewer offers at most one suggestion per file. Parse errors come first, followed by analyzed
code with importers and no observed direct test import, then files that import locally changed
dependencies, then files with at least five distinct importers. Five is a display heuristic.
Within a group, more importers sort first, followed by path. Static references do not establish
actual coverage, user impact, bugs or runtime behavior. A blank list can reflect incomplete analysis.

## Investigate a handover

Run `repohunter investigate --repo . -o investigation.html` from an authorized Git checkout. Choose a new output name. Open **Review findings**, filter by reviewer, then select a file to inspect its direct neighborhood in 3D. The offline report includes paths, identifiers and metadata. Inspect it before sharing.

Add `--live` to serve this snapshot on 127.0.0.1 until Ctrl-C. Other local processes may read the map while the viewer runs. Use `--no-open` to open the printed address yourself. The browser shows the latest actual reviewer states. Short reviews can finish before the first refresh. The saved HTML and public example show recorded results only.

- Architecture ranks up to eight files by distinct direct importing files and highlights the first three. Test evidence selects up to three with no direct test imports. Neither measures runtime use or test coverage.
- Security applies scan rules to tracked top-level scan candidates and agent instructions within the map's text scope and an 8 MB aggregate budget. Excluded files stay excluded. It groups literal installer examples and omits excerpts. No script runs. Use `scan --full` separately for broader remote checks.
- "Which model wrote the lines" counts surviving lines per model named in `Co-Authored-By` lines (git blame joined to each commit; a squash merge's body counts when its own trailer names no model). Files take the color of their top model. Names are self-reported; a shallow clone leaves older lines unknown, and a published map saved before this view says to rebuild.
- Provenance surfaces declared license signals, commit markers and matching nonempty source file hashes within this checkout. Markers can be missing or misleading. Matching bytes cannot establish copying, authorship or rights.
- Challenge rechecks citations, counts and allowed statements for ranked findings. It reports excluded paths and unresolved imports. Verify the underlying snapshot and conclusions independently.
- Reviewer failures produce a partial report and exit code 1. A completed review offers questions for people to investigate, never a safety or investment verdict.

### Optional question selection

Without a model all reviewers use local rules. Add `--model <installed-model>` for local Ollama on 127.0.0.1:11434. Use a trusted local installation and local weights. No model download is initiated by RepoHunter.

To authorize a remote request, include **all three** options `--provider NAME --model MODEL_ID --allow-remote`. Choose a compatible model from your account and set its key in your environment. The choices are `claude` (ANTHROPIC_API_KEY), `gemini` (GEMINI_API_KEY) and `openai` (OPENAI_API_KEY). Provider charges and retention policies may apply. Each invocation selects one provider with no fallback.

The model receives a fixed instruction, generated IDs and two import counts per ranked file. RepoHunter sends no source, filenames, repository identifiers or scanner excerpts. It accepts only a known ID and a predefined topic. The displayed question comes from a fixed list. Verify the chosen priority before acting.
