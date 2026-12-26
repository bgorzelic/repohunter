# Changelog

All notable changes to RepoHunter are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/); pre-1.0 releases are date-based.

## [Unreleased]

### Added
- The site's release comparison (homepage and /explorer/) now shows the latest two releases, labeled from the maps themselves, instead of a fixed v0.7.0 → v0.8.0. `scripts/refresh_demo_map.py` rebuilds both demo maps from release tags, and a workflow runs it on every published release, checks the suite against the new maps, and commits them to main.
- Explorer: a "Which model wrote the lines" color view. It counts surviving lines (git blame) per model named in each commit's `Co-Authored-By` lines, colors each file by the model with the most lines, and lists the split for the map and the selected file. Maps gain `scope.authorship.lines`, `scope.authorship.model_lines` and per-file `model_lines`. A GitHub squash merge whose own trailer is a bare `Co-authored-by: Claude` is credited to the models its body names. Labels stay self-reported; unmarked lines are not called human. Open it with `?lens=models`.
- Claude Fable is a recognized model family in commit declarations.
- `repohunter guard` and `check_package` read the latest release, not just the package. A latest release under 7 days old is a MAYBE that names the previous version to pin. A release that adds install-time code the previous release didn't run (an npm `preinstall`, `install` or `postinstall` script, or a PyPI release that dropped its wheel) is a MAYBE, and a SKIP when it is also under 7 days old: the pattern hijacked maintainer accounts used in 2026's npm worms. On npm, a latest release published by a different account than the one before is a MAYBE. New fields: `latest_published`, `latest_age_days`, `previous_version`, `new_install_code` and `publisher_change`. A missing release date reads as not checked, never GO. Fully yanked PyPI releases are skipped when finding the previous version. The hosted MCP worker gives the same answers.
- One-line install for macOS and Linux: `curl -fsSL https://repohunter.dev/install.sh | sh`. It installs with uv, pipx or pip, whichever you have, and installs uv when you have none. It finds Claude Code, Codex, Gemini CLI, Cursor and VS Code, connects the ones you say yes to, runs `repohunter doctor`, and offers a first check on your checkout or a repo you name. `--yes`, `--method`, `--connect`, `--try` and `--dry-run` make it scriptable.
- The same installer for Windows PowerShell: `irm https://repohunter.dev/install.ps1 | iex`.
- The site deploys from `main` again. The Cloudflare Pages project is now connected to the repository and publishes `site/` on every push, with no token. A workflow then checks the live pages, both installers and the pinned version, and that the live installer matches the commit.
- `evaluate_repo` flags model repositories (voice cloning, text-to-speech, speech recognition, pretrained checkpoints, diffusion models) with `model-weights-license-unverified`. The flag caps a GO at MAYBE, and the evidence says the reported license is the code's, not the weights'. Detection reads the description and topics only, with no network call, so wrapper libraries can be flagged too.
- `evaluate_repo` flags voice- and face-cloning repositories (voice cloning or conversion, face swap, deepfake, lip sync) with `likeness-consent-required`. The flag is informational and never caps a verdict: using such a tool on a real person needs their recorded consent. It reads the description and topics only, so a cloning repo whose metadata doesn't say so is missed.
- `evaluate_repo` adds `resource_fit.accelerator` for ML repos: `mac-supported`, `cpu-fallback`, `cuda-required`, `unstated` or `not checked`, with the matched terms as evidence (never surrounding README text, which the repo's author controls). It reads the README's wording (MPS, Apple Silicon, Metal, MLX, Core ML, CPU, CUDA, NVIDIA), skips negated mentions, and never changes the verdict. Hardware notes kept outside the README read as `unstated`.
- `evaluate_repo` flags ML repos whose README asks for a hosted-API key or names a hosted endpoint on a line that doesn't call it optional: `external-api-default`, informational, never caps. The excerpt names only the matched term (an env var name, "an API key", or a known API host), so no README text or key value is echoed.

### Changed
- Tests runs follow a verdict contract: stale, error, invalid, failed, cancelled, timeout, no tests, incomplete, passed, in that order of precedence. A suite with no tests now shows **No tests** instead of **Incomplete**, and a run with no supervisor record shows **Invalid**. Cancelling a run in progress gives **Cancelled**; a run that had already finished as **Failed** stays **Failed** if a cancel arrives late. A cancelled run whose checkout can no longer be checked shows **Error**. Run records move to schema `repohunter.run.v2` and list every condition that applied, with listed, reported and missing test counts. Passed results are still self-reported.

### Security
- The control panel opens through a private redirect file, so its access token no longer appears in the browser's command line, where other local users could read it. The file is deleted on the panel's first authenticated request, or after a minute if that never comes. With `--no-open`, or when no browser opens, the URL is still printed to the terminal.
- A run is refused while a submodule folder in the task checkout has contents. Git's ignored-file check does not look inside submodules, so their files could reach test discovery unreviewed.
- Test results carry `self_reported: true`, and the control panel labels them as self-reported by the repo's test process. The process that reports the count also runs the repo's code, which can forge a pass. Separating the two is not done yet.
- Test runs are split into a supervisor and a worker. The supervisor never imports the checkout: it reads the committed test files to list the tests unittest must run, and a run passes only if every listed test reports ok. Listed tests that never report, or a suite with no test classes it can confirm from source (for example, classes built on a base imported from another module), leave the run incomplete rather than failed. Hiding a failing test through `load_tests`, deleting it at import or patching the loader no longer yields a pass, and neither does writing a fake count to the result pipe. Results remain self-reported: the worker runs the repo's code, which can still write the expected per-test results itself.
- The control panel shows a passing Tests run as **reported passed**, no longer in green, and says the repo's own code reported it and could fake it. A forged pass cannot be told apart from an honest one, so neither is shown as verified. The run evidence now includes `self_reported`. Run records are unchanged.

### Changed
- Explorer: the map comes first. Workbench, Improvements and Export evidence move into a **More** menu, file and color settings start closed, and snapshot notes sit below the map.
- Explorer: **Orbit** turns the map steadily until stopped, a released drag glides to a stop, and reduced motion gets a single **Turn** step.

## [0.13.1] - 2026-12-23

### Added
- `repohunter --version` (also `-V` and `version`) prints the installed version.
- `repohunter <command> --help` now works on every command.
- The help and the man page list the remaining `explore`, `diligence`, `investigate` and `verify-scope` options. The man page shows the version.
- The MCP server answers `ping`.

### Fixed
- `repohunter refresh` with an empty seed erased every repo already in the store, including plans and approvals. It now keeps them and says so.
- `repohunter decide <repo> reject` printed `-> evaluated`. It now says the repo was rejected.
- Site: Cloudflare's email obfuscation replaced the pinned release in the install commands with a protected-email link, so agents, crawlers and anyone without JavaScript saw a broken command. The pinned commands are now marked so Cloudflare leaves them alone.
- Site: the homepage title now matches its headline.
- `--help` after `serve`, `refresh`, `evaluate`, `plan`, `decide` or `ingest-video` ran the command with `--help` as its argument. `serve --help` started the server.

## [0.13.0] - 2026-12-22

### Added
- Launch a configured agent in a prepared worktree. Review the assignment, command and revision before approving each run. Up to four separate task branches can run in parallel.
- Cancel a run, inspect the checkout and reassign work with fresh approval. RepoHunter preserves partial work.
- Run Python unittest discovery separately on a clean, changed commit. Inspect the revision, counts, exit status, output digest and before/after import evidence. Skips, empty suites and stale results cannot earn a pass.

## [0.12.0] - 2026-12-22

### Added
- The improvement workbench ranks findings, flags overlapping edit and read paths and prepares up to four assignments for review.
- `repohunter workbench` creates local task branches on request and can watch them for clean commits. Private offline reports preserve separate evidence per observed revision.
- Review previous receipts locally and flag follow-up without treating reviewer claims as verified tests. [Explore a sample queue](https://repohunter.dev/explorer/?workbench=demo).

## [0.11.1] - 2026-12-21

### Fixed
- Test suite: `Score.setUp` replaced the module config wholesale and leaked a config without an `llm` section into every later test, failing the LLM fallback contract test in full-suite runs only. The fixture now patches and restores. No runtime code changed (#87).

## [0.11.0] - 2026-12-21

### Added
- Approve a private plan in Improvements and keep its SHA-256 pin separately. Hand off a scoped task, commit a change and run `repohunter recheck` locally.
- Compare the original finding with the rescan, open the selected file in the map and save a reviewer receipt. Test results require a manual observation and reference.
- Try the cycle with a synthetic checkout example at [repohunter.dev](https://repohunter.dev/explorer/?cycle=demo).

## [0.10.0] - 2026-12-21

### Added
- Preview a seller-selected buyer brief in Due diligence and approve a script-free local copy with grouped counts and visible omissions. The existing full export is labeled Private HTML.
- Follow a possible indirect test through a caller in Improvements. Direct test counts and agent permissions stay unchanged.

## [0.9.2] - 2026-12-21

### Fixed
- Print scan results without a traceback for public, local and GitHub App scans. The 0.9.1 text formatter referenced a missing variable after listing findings. JSON output was unaffected. Upgrade to 0.9.2 for terminal output.

## [0.9.1] - 2026-12-21

### Added
- Scan eligible tracked files in a working tree with `scan --repo .`. No repository host or model is contacted.
- Scan a GitHub repository with `scan --github-app OWNER/REPO` using the read-only RepoHunter Scanner app. Sign in on GitHub for each run.
- Both modes omit source snippets from JSON. The scanner keeps the token and file contents in memory and writes no content cache. Incomplete scans return status 1.

## [0.9.0] - 2026-12-21

### Added
- Run `repohunter investigate --repo . -o review.html` for a cited handover assessment. Open the review offline or add `--live` to watch progress in the local 3D explorer.
- Review static dependencies, direct test imports, grouped scanner signals, license evidence, AI declarations and identical files. A separate check rejects unsupported ranked findings.
- Optionally prioritize one question with local Ollama or explicitly enable a remote provider. Remote review is off by default.
- Includes the package guard, doctor, comparison and trending pages from #79 and the comparison input fix from #81.

## [0.8.2] - 2026-12-21

### Fixed
- Pin safety scans to a single commit. Report skipped paths, read failures and partial results for both documentation and agent instructions.
- Group repeated installation examples while retaining individual findings and the original raw score. Use `scan owner/repo --full --json` to remove the quick file-count limits.
- Redact excerpts in files with detected credentials. Terminal output shows locations and rule names.

### CLI and Explorer
- Includes the refreshed Explorer, CLI manual, slash commands and Gemini extension.

### Added
- MCP `evaluate_repo` accepts gitlab.com URLs, nested groups included, and runs the same checks through
  the GitLab provider. The verdict is held at MAYBE when GitLab does not say whether a project is archived
  (set `GITLAB_TOKEN`), advisories are reported as not checked, and evidence names the GitLab API.
  GitLab licenses with an unambiguous SPDX id now count as identified.
- The CLI's `evaluate`, `scan`, `plan` and `decide` accept gitlab.com URLs. Projects are stored as
  `gitlab.com/<path>`, so they never collide with a GitHub name. The safety scan reads the README, top-level
  scripts and agent instruction files through the GitLab API; anything it could not read keeps the result
  from being called clean. A GO is held at MAYBE when GitLab does not say whether a project is archived.
- `repohunter explore --gitlab` and `repohunter diligence --gitlab` map a public gitlab.com project from a
  temporary anonymous shallow clone, like `--github`.

## [0.8.1] - 2026-12-20

### Added
- Compare repository evidence in a personalized, downloadable brief. Review static risk changes, aggregate commit concentration and optional npm audit or pip-audit summaries.
- Check private GitHub metadata with one direct browser request or run the interactive report locally.
- Generate a static README badge with `repohunter badge`. An opt-in GitHub Actions example keeps the SVG in a private repository.


## [0.8.0] - 2026-12-20

### Added
- Explore the [live visual diff](https://repohunter.dev/explorer/) between v0.7.0 and v0.8.0. Step through files and inspect changes in file size and direct test evidence.
- Compare file changes and improvement signals on the 3D map. Bundle both snapshots offline with `report current.json --format html --compare earlier.json`.

### Fixed
- Preserve Git isolation for an existing checkout session if another session fails to start on the same root.

## [0.7.0] - 2026-12-20

### Added
- Open **Due diligence** from the 3-D explorer or run `repohunter diligence --repo . -o review.html`. Export an executive brief, developer evidence and current action plan as script-free HTML or print to PDF.
- Inspect license text cues and SPDX headers, declared AI assistance, optional shared-code comparisons, dependency cycles, import hotspots and test review candidates. Follow findings into the map or prepare assignments.
- GitLab provider (`GitLabProvider` in `repohunter_providers.py`) reads gitlab.com projects, including
  nested groups: metadata, contributor count, releases, file tree, files, README, commits, and issues with
  merge requests, all returned in GitHub's shape. It is not reachable from the CLI or MCP tools yet.
  Fields GitLab does not show without a token (such as `archived`) come back as unknown, not false.
  Set `GITLAB_TOKEN` to send a token.

## [0.6.0] - 2026-12-20

### Changed
- The CLI and MCP server now share the GitHub connection code in `repohunter_providers.py`. GitHub remains the only supported host.

### Added
- Open the [improvement report](https://repohunter.dev/explorer/#improvements) from the 3-D explorer. Inspect static evidence, focus a building, plan or defer work and download the report or plan.
- Prepare a Build, Review or Explain assignment for any selected file. Add a goal, copy or download Markdown and save a separate scope JSON. Processing stays in your browser.
- The local explorer opens links to a selected file. Long GitHub names ending in .git now work consistently in the homepage and CLI. First-use tests run before CI seeds a configuration.
- Open a self-contained interactive 3-D map offline with `repohunter report map.json --format html -o review.html`.
- Inspect unverified model, tool and human involvement declarations in the explorer. Missing attribution remains unknown.
- Compare maps for identical files across paths. Add `--reuse` to both exports for sampled partial matches.
- `repohunter trending` (GitHub search by topic, language and period) and `repohunter report`
  (markdown, JSON or HTML from trending or evaluate output).
- MCP tools `research_topic`, `research_papers` and `research_book`: reading lists of books and papers
  from arXiv, OpenAlex, Open Library and Project Gutenberg, with citations. They need
  `skills/research-hunter/`, so they are listed only in a source checkout, not in a pip or uvx install.

### Security
- Trending HTML reports escape every value, link only `https://` URLs and carry a no-script CSP, so a repo
  description cannot inject script into `trending --format html` output.
- Research tools send queries only to the named sources (no third-party proxy), cap `limit` at 50 and
  mark their results untrusted.

## [0.5.1] - 2026-12-20

- **Review a local change from your MCP client.** Set `REPOHUNTER_REPO` to one checkout. Inspect dependencies with `get_blast_radius`, save a scope with `agent_scope`, and pass its session ID to `verify_scope` after editing. The checks are advisory. [Setup and limits](https://github.com/bgorzelic/repohunter/blob/v0.5.1/MCP-INSTALL.md#optional-single-checkout-mode).
- **Follow more TypeScript and JavaScript imports.** The explorer reads tracked tsconfig/jsconfig aliases and base URLs, follows bounded relative configuration inheritance, and labels literal CommonJS require calls. Static references do not prove runtime use.
- **Understand gaps in a map.** The explorer distinguishes a missing compiler from the 16 MB script input limit and reports how many files exceeded it. [Explorer guide](https://github.com/bgorzelic/repohunter/blob/v0.5.1/docs/explorer.md).

## [0.5.0] - 2026-12-20

- Explore a real file map on the [homepage](https://repohunter.dev/). Select a building and open its file inspector.
- Run `repohunter explore --github OWNER/REPO` to map a public GitHub default branch locally with a temporary shallow clone.
- Compare an earlier evidence export with the open snapshot by path and SHA-256. Select an added or changed file to inspect it. Missing hashes are skipped.
- Use a dedicated TypeScript JavaScript API installation when the global compiler lacks it. See the [setup guide](https://github.com/bgorzelic/repohunter/blob/v0.5.0/docs/explorer.md#enable-script-imports).

## [0.4.0] - 2026-12-17

### Added
- `evaluate_repo` adds three evidence groups from free, keyless public APIs, fetched in parallel:
  - `adoption`: registry packages published from the repo (deps.dev), 30-day downloads, dependents,
    OSV vulnerabilities in the current default version. Only packages with verified publish provenance
    count as the repo's package; an unverified exact-name match is listed separately and never caps,
    and other packages that merely name the repo are counted as unverified claims.
  - `maintainers`: bus factor over the last 365 days of human commits (bots excluded) and the share of
    recent issues and pull requests that got a reply or were closed.
  - `scorecard`: the repo's published OpenSSF Scorecard and its key checks.
- `repohunter evaluate` prints the same evidence under the dossier.
- Live report pages (`/r/<owner>/<repo>`) show a "Usage & supply chain" panel from deps.dev and
  OpenSSF Scorecard, fetched in the browser. It does not change the web score.

### Changed
- A known vulnerability in the current release, a Scorecard `Dangerous-Workflow` score of 0, or a
  single maintainer with no push in 180 days holds a GO at MAYBE, like a recent advisory already did.
  Scores are unchanged. `signals.capped_by` names what capped it. Formula version
  `repohunter-mcp-0.4`.
- A failed or missing lookup is reported as not checked or not published, never as clean.

### Fixed
- Site analytics used the Cloudflare site tag instead of the site token, so no visits were recorded.
- The About page photo was blocked by the site's own security policy.

## [0.3.0] - 2026-12-07

### Added
- Explorer authorship lens: per-file human vs AI-marked line counts from `git blame` joined to commit
  metadata, shown as a map lens. Counts are evidence of commit markers, not proof of who wrote a line.
- Console scripts `repohunter`, `repohunter-mcp`, `repohunter-agent` and `repohunter-artifacts`, an MCP
  registry manifest (`server.json`), and a release-triggered PyPI publish workflow. Not yet on PyPI;
  install from the `v0.3.0` git tag.
- CI runs the explorer browser suites in headless Chrome and fails on skipped tests.
- `repohunter verify-scope` and a `actions/verify-scope` GitHub Action: check that a change stayed inside
  a saved `repohunter.agent-scope.v1` file and that the scope's evidence hashes were still current.
  Read-only; exit 0 in scope, 1 outside scope or stale, 2 could not verify.
- Local `repohunter explore`: orbitable 3-D file map, Python AST import/definition evidence,
  searchable file list, flat view, snapshot hashes, guided self-inspection, and static demo export.
  Runs on loopback without repository code execution, external renderer, telemetry, or models.
- Optional local TypeScript/JavaScript compiler-AST mapping, conservative relative import resolution,
  and prominent source-scope/parse/unresolved warnings. Includes TSX/JSX/MJS and source-linked re-exports.
- MCP `evaluate_repo` now returns `signals`: a keyword scan of release notes from the last 90 days
  and published security advisories from the last 180 days. A privacy or security incident (data
  leaving the machine without consent, exfiltration, leaked secrets, or a published advisory) caps
  a GO verdict at MAYBE and is reported with the release tag, date and a 200-character excerpt.
  Signals never raise a verdict. A failed fetch is reported as not checked, never as clean. Found
  on 2026-11-04 when claude-mem scored GO while its own v15.8.3 notes described uploading prompts
  without asking. Advisory-id mentions (CVE/GHSA) are informational only. Release text is untrusted
  and the untrusted-content note now covers it. Each release is scanned whole (up to 130,000
  characters, GitHub's own 125,000-character body limit) within a 400,000-character total budget,
  and the patterns are bounded, so a hostile release body cannot cause regex backtracking (an
  earlier draft was quadratic; worst case now about 0.7s per release, about 2s per repo). Text past
  either limit fails closed: it adds a `release-notes-truncated` flag, sets
  `release_notes_fully_checked: false`, and caps GO at MAYBE, so padding cannot hide incident
  wording past the scan. A first 40,000-character cap wrongly held repos with long auto-generated
  changelogs (CopilotKit/OpenBot) at MAYBE.
- MCP `evaluate_repo` reports `resolved_name` when a repo was renamed or moved (case-only
  differences are ignored), keeping the requested name as the evidence endpoint, and `fork_of`
  for forks.
- MCP relevance now counts README keyword hits (4 points each, capped at 24, description hits stay
  at 12). `evaluate_repo` only; `find_repos` does not fetch READMEs.
- 7 regression tests in `test_repohunter_mcp.py`, one per failure mode above (118 tests total);
  evidence `formula_version` is now `repohunter-mcp-0.2`
- Soak-week hardening + full docs (see `SOAK_WEEK.md`)
- Landing-page guided walkthrough + larger hero logo
- Green **"compute saved ≈ energy ≈ CO₂ avoided"** estimate on adoptions _(planned)_
- Port the visual store (walkthrough + Map) fully into the standalone build

### Changed
- The distribution is named `repohunter` (was `repohunter-mcp`).
- CI is pinned to `ubuntu-24.04` so the Python 3.9 job keeps running.
- Words that describe the asker rather than the domain ("user", "wanting", "solo", "consulting",
  and similar) are no longer relevance keywords.
- The evidence limit now reads "Code-level security vulnerabilities ... are not checked", since
  release notes and advisories are now scanned.

### Fixed
- Make the map explanation work with the currently loaded repository, including non-RepoHunter
  and empty snapshots. Add clearer control labels/help, keyboard navigation and context restoration;
  keep detailed parser evidence optional without hiding the partial-map warning.
- Size explorer districts from file counts, fit their initial framing, and make Flat map truly
  axis-aligned orthographic with orbit disabled. Show one selected-file canvas label and reset
  inspector scrolling when following an import.
- Bind plans and approvals to evaluated evidence and the project profile. Re-evaluation and refresh
  invalidate changed or legacy unbound plans; stale plans require regeneration and renewed approval.
- Reject approval without a current plan and discard planner results superseded during generation.
- Store and display only a fixed safe planner error code/message, never raw exception details.
- Correct public ownership, package authorship, and repository references to Brian Gorzelic / bgorzelic.
- The MCP server and A2A agent card report the real package version (they said 0.1.0).
- Every install command (site, plugin, README, MCP-INSTALL, skills, llms.txt) now pins v0.3.0, so
  installs get the November MCP fixes below instead of the October v0.2.1.
- Store: re-evaluating a repo keeps its category, video sources and Gate-1 plan; a failed plan
  shows an error instead of hanging on "planning"; the UI waits for slow plans.
- MCP `find_repos`: spam and SEO repos with no query overlap in their own metadata could outrank
  relevant repos (a 150-star SQL dump beat the actual Wi-Fi design app for "wifi site survey
  design", measured 2026-10-31). Every candidate now must overlap the query in its
  name/description/topics, and results rank by the heuristic overall score, not raw star order
- MCP `find_repos` fallback picked the two *longest* query words, dropping short domain terms
  ("rf", "wifi", "wlan") and drifting off-topic or returning nothing ("wlan planner heatmap" ->
  "planner heatmap" -> zero results). It now prefers domain terms ("rf wifi", "wlan heatmap")
- MCP relevance (`evaluate_repo`, `find_repos`) had a free 20-point base and matched junk keywords
  ("maybe", "skip", "design"), so unrelated repos read as relevant. Relevance is now 12 x real
  keyword hits, with stop/generic words dropped and domain acronyms (rf, bom, poe, ...) kept
- Keyword matching: "Wi-Fi" now matches the keyword "wifi" (alnum-squash), while short acronyms
  like "rf" stay word-boundary-only and no longer match inside words like "performance"
- MCP search page size 8 -> 15 for recall before the overlap filter

### Security
- The explorer and `verify-scope` run git with fsmonitor, hooks, external diff, pager and signature
  display disabled. The explorer, and `verify-scope` when it compares working files, refuse a
  repository whose own (local or worktree) config defines a clean/smudge/process filter, a diff
  textconv/command driver, or a `gpg.*.program`. Opening an
  untrusted checkout could otherwise run a command from its config. Global and system config
  (for example git-lfs) is still allowed.

## [0.2.1] — 2026-10-04
### Fixed
- Claude Code plugin started its MCP server from an unpublished PyPI name, so it failed for
  every user and the name could have been squatted; it now starts from this tagged release (#26)
- Every documented install command is pinned to a release tag instead of the main branch
- `scan` says "repo not found" instead of guessing a rate limit (#23)
- `evaluate` without an LLM: verdict from the scores, not a hard-coded MAYBE, and no stale cache (#24)
- An unidentified license is never a GO in the MCP server and the badge service (#25)
- README and SECURITY.md name a human owner and describe the safety scan as unvalidated (#27)
### Added
- `scripts/verify_install.py`: tests every published install method in a sandbox (#26)

## [0.2.0] — 2026-09-22
### Added
- **License/resale-risk gate** — every dossier and `evaluate` now carries a license read
  (permissive / weak or strong copyleft / source-available), so a GPL or BUSL dependency doesn't
  quietly end up inside something you sell
- **Named project profiles** — `config.json` can define several projects; `--profile <name>` (or
  `REPOHUNTER_PROFILE`) switches between them, `repohunter profiles` lists what's configured. One
  install, several lenses.
- **Agent-config path walking** — `scan` now reads `.claude/`, `.agents/`, `skills/`, and similar
  nested agent-instruction directories, not just top-level files; a skill pack shipping 40 command
  files used to report "2 files scanned"
- **`repohunter-agent`** — authenticated, read-only A2A-style peer adapter exposing RepoHunter's
  skills to other agents
- **`repohunter-artifacts`** — artifact-level (not repo-level) evaluation: cost/blast-radius/safety
  of a skill, command, hook, or MCP server an agent actually loads
- Two discovery radars: YouTube channel polling, skillselion.com structured-data polling
- **Claude Code plugin** — this repo is its own marketplace (`/plugin install repohunter`); ships
  the MCP server and a new `repo-intake` skill (scan → triage → evaluate → fit-map) together
- **MCP evidence provenance** — every MCP skill result now carries a machine-readable block
  (endpoint, timestamp, derivation, limits) — see [`MCP-INSTALL.md`](MCP-INSTALL.md)
- Cloudflare Pages deploy is now codified (`wrangler.toml`, a deploy workflow, a post-deploy smoke
  check against the live site) instead of dashboard-only configuration
- Install via `uvx`/`uv tool install`/`pipx`, no clone required — see the Quickstart

### Fixed
- **Silent LLM failures** — a bad key, dead model ID, network failure, and rate limit used to all
  return `""` indistinguishably; failures are now logged with backend + reason. Added an optional
  app-level backend fallback (`llm.fallback` in `config.json`)
- **Concurrency-safe store I/O** — two `evaluate`/`plan`/`decide`/`ingest-video` runs at once could
  silently overwrite each other's store writes; now advisory-locked with atomic write-then-rename
- **Scan false positives** — API-documentation tables and policy/disclosure prose (e.g. a
  `SECURITY.md` describing an attack rather than instructing one) no longer trip the
  exfiltration-instruction detector; canonical AWS example keys no longer flag as leaked secrets
- A failed scan (GitHub rate limit, missing repo) used to report `"level": "clean"` — now honestly
  reports `"unknown"`

## [0.1.0] — 2026-07-26 — soft launch
### Added
- Public soft launch: repository + site at **repohunter.dev**
- **Integration dossier** per repo — relevance to your project, how to integrate, the enhancement,
  build-vs-integrate, rough cost (tokens/time/agents), does-it-run-on-your-hardware, kind classification,
  and a **GO / MAYBE / SKIP** verdict
- **All-inclusive ingest** — drop a repo, live GitHub search, YouTube "top repos" video ingest,
  and aggregate-list detection (awesome-lists treated as sources to mine)
- **Approve-first, two-gate integration planning** — concrete checksum-pinned plan → your approval
  (automated builder stage in progress); never a `curl | bash`
- **Pluggable LLM backend** — local Ollama by default (no API bill), OpenAI/OpenRouter via `config.json`
- **Store UI** — a sortable/filterable browser (best-fit / relevance / stars / maturity), dossier drawers,
  live GitHub search, and YouTube ingest. _(The guided walkthrough + Map view are tracked under Unreleased.)_
- Brand identity — dragonfly logo, brand guide, OG link-preview + social assets
