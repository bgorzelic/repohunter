<!-- mcp-name: io.github.bgorzelic/repohunter -->
<p align="center"><img src="site/og.png" alt="RepoHunter — reuse, don't reinvent" width="760"></p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-b8ff3c" alt="MIT">
  <img src="https://img.shields.io/badge/local--first-%E2%9C%93-38bdf8" alt="local-first">
  <img src="https://img.shields.io/badge/AI-pluggable%20(Ollama%20%2F%20your%20key)-a78bfa" alt="pluggable AI">
  <img src="https://img.shields.io/badge/install-uvx%20%2F%20pipx-2b6cb0" alt="installable via uvx or pipx">
  <img src="https://img.shields.io/badge/MCP-server%20%2B%20Claude%20Code%20plugin-f5a623" alt="MCP server and Claude Code plugin">
</p>

<p align="center"><b>Reuse, don't reinvent.</b> Find great open-source code, see how it'd fit <i>your</i> project and <i>your</i> hardware, what you'd gain, and what integrating it costs — then adopt it, on your terms.</p>

<p align="center">
  <i>Built on open source. Kept open source. Given back.</i><br>
  <sub>Created, owned, and maintained by <b>Brian Gorzelic</b> (<a href="https://github.com/bgorzelic">@bgorzelic</a>). AI-assisted, human-directed, and human-accountable.</sub>
</p>

---

> **Status: early & moving fast.** The engine and UI exist and run inside their origin project; this
> is the standalone extraction being generalized for everyone. Expect rough edges — and rapid,
> agent-driven improvement.

## Visual diffs

[Explore what changed in 3D](https://repohunter.dev/explorer/) between v0.7.0 and v0.8.0.
Choose **Next change** to step through files or **Review file and test changes** to compare findings.
For your own repository, save an evidence JSON before and after a change, then create a single offline report.

```sh
repohunter report after.json --compare before.json --format html -o changes.html
```

The [comparison guide](docs/explorer.md#visual-differences-between-two-maps) explains how to read the colors and where the evidence stops.

## Investigate a handover

[Explore a recorded review in 3D](https://repohunter.dev/explorer/#investigation). In an authorized checkout, run

```sh
uvx --from repohunter==0.13.1 repohunter investigate --repo . --live -o investigation.html
```

**[Try the improvement workbench](https://repohunter.dev/explorer/?workbench=demo)** · [Prepare parallel local branches](docs/explorer.md#improvement-workbench)

Review ranked findings on a 3D map, approve up to four compatible tasks and let RepoHunter watch each branch for committed changes. On macOS and Linux, [open the local run panel](docs/explorer.md#local-agent-control) to launch a configured agent, approve Python tests separately and see which commit passed. Agents run with your permissions and may share code with a provider. The public example simulates launches.

[Try an improvement cycle](https://repohunter.dev/explorer/?cycle=demo) · [Local walkthrough](docs/explorer.md#run-an-improvement-cycle)

Start with a clean Git checkout and run `repohunter diligence --repo . -o ../baseline.html`. In **Improvements**, approve a file scope and keep the plan and command separately. Commit the change, run your tests and use the saved `repohunter recheck` command. The offline report separates scope, static findings and reviewer-reported behavior.

Choose **Review findings** and follow a citation to its neighbors. Buyers can inspect license signals, investors can trace dependencies, and engineers can ask for test evidence. Press Ctrl-C to close the local viewer. Omit `--live` for the offline report alone. Rules work without model access. See [scope, limitations and optional providers](docs/explorer.md#investigate-a-handover).

## Code due diligence

[Open the sample report](https://repohunter.dev/explorer/#diligence) or make one for your own Git checkout.

```sh
uvx --from repohunter==0.13.1 repohunter diligence --repo . -o review.html
```

Open the file locally. Read the executive brief, jump from an import hotspot into the 3-D map, and prepare a scoped task for a developer. Choose **Buyer brief** to preview selected count ranges, omissions and limitations, then approve a local, script-free download. Open that copy separately to print it. Keep **Private HTML**, the interactive report and its **Print / PDF** view internal because they include identifiers and paths. See [what the report measures](docs/explorer.md#code-due-diligence).

### Private repositories

**No terminal?** [Scan a local folder or connect GitHub](https://repohunter.dev/connect). Review the selected files before the browser reads them. Local checks work offline after loading. For private GitHub scans, our sign-in service briefly handles the GitHub App token. The browser reads files directly from GitHub. [See the alternatives and limits](docs/private-scans.md).

**Already cloned?** From the root of an authorized checkout run

```sh
uvx --from repohunter==0.13.1 repohunter scan --repo . --full
```

**Only on GitHub?** [Install RepoHunter Scanner](https://github.com/apps/repohunter-scanner/installations/new) with **Only select repositories**. Replace OWNER/REPO and run in a terminal

```sh
uvx --from repohunter==0.13.1 repohunter scan --github-app OWNER/REPO --full
```

Enter the code from your own terminal at [GitHub device sign-in](https://github.com/login/device). The CLI reads eligible files directly from GitHub. It writes no token or content cache. [See scope, privacy and removal instructions](docs/private-scans.md).


[Private metadata lookup](https://repohunter.dev/r#private) uses a single GitHub request. Use a short-lived, fine-grained token limited to the repository with **Metadata read**. The full report runs locally from a checkout. [Static badge setup](https://repohunter.dev/badge#private) keeps your README independent of the public badge service.

Compare an earlier exported map, add your team and client names and import an existing audit summary. Each option is optional.

```sh
repohunter diligence --repo . --compare previous.json --audit audit.json \
  --prepared-by "Engineering" --prepared-for "Acquisition review" -o comparison.html
repohunter badge --repo . -o badge.svg
```

See [private workflows and evidence limits](docs/explorer.md#private-workflows).

## Why RepoHunter exists

I have a habit: I watch YouTube videos and dig through GitHub for hours, just to keep up with all the
incredible open-source software people ship every week. I find it genuinely *fascinating* — and I kept
wishing I had **one place** to capture it all, actually understand it, and figure out what's worth
adopting for what I'm building.

RepoHunter is that place. And I want to be clear about the spirit of it: **this is about promoting great
open-source work, not taking it.** Every repo RepoHunter surfaces links straight back to its authors —
the whole point is to send them attention, stars, and users. Reuse, *with credit*. If RepoHunter helps
you find something worth using, go **star it and thank the people who built it**.

— Brian

## Why RepoHunter is different

The web is full of repo **health scorers** — they tell you *"is this repo well-maintained?"* (0–100 on
docs, tests, CI, activity). Useful, but that's not the decision you actually face.

RepoHunter answers the real question: **"Should *I* adopt this, for *my* project, on *my* machine — and
what will it cost me?"** For any repo it writes an **integration dossier**:

- **What it is** and **why it's relevant to your project** specifically (not a generic grade)
- **How you'd integrate it** and **the enhancement** you'd gain
- **Build it yourself, or integrate?** — the honest call, with reasoning
- **Rough cost** — tokens · time · agents, plus ongoing upkeep
- **Does it run on your hardware?** — a real resource/horsepower fit check
- A **kind classification** (tool / library / MCP server / model / *aggregate-list* / reference…) →
  the *right move* (integrate the code, add as a discovery source, mine for candidates, or skip)
- **Can you actually ship it?** — a license/resale-risk read (permissive / weak or strong copyleft /
  source-available), so a GPL or BUSL dependency doesn't quietly end up inside something you sell
- **Is anyone actually using it?** — the registry package published from the repo (deps.dev), its
  30-day downloads and dependents, and known vulnerabilities in its current version (OSV). Only packages
  with verified publish provenance count; others that merely name the repo are counted, never trusted
- **Who keeps it alive?** — bus factor (the fewest people behind half of last year's human commits)
  and how often recent issues and pull requests got any reply or were closed
- **OpenSSF Scorecard** — the repo's published score and key checks (code review, branch protection,
  signed releases, dangerous workflows), when one exists
- A verdict: **GO / MAYBE / SKIP**. The new signals never change the score; a serious finding (a known
  vulnerability in the current release, a Scorecard dangerous workflow, or a lone maintainer with no
  push in six months) holds a GO at MAYBE and says why in `signals.capped_by`

Health scoring is a commodity RepoHunter *uses as an input* (OpenSSF Scorecard, deps.dev, OSV). The
layer above — the personalized adoption decision + a plan to actually adopt it — is the new part.

## An all-inclusive ingest point

Point RepoHunter at code from anywhere and it lands in one place to evaluate:

- **Drop a repo** — paste an `owner/name` or URL
- **Search live** — free summaries; you only spend tokens on the ones worth a deep look
- **Drop a YouTube video** — those "Top 10 repos every dev should know" videos → RepoHunter pulls the
  repos out and adds them as candidates
- **Aggregate lists** — awesome-lists are recognized as *sources to mine*, not code to install

## Adopt, don't just rate

Approve-first integration planning: RepoHunter drafts a concrete, reviewable plan for adopting a repo —
and if a piped `curl | bash` slips into that plan, it **flags it and downgrades the verdict** instead of
presenting it as safe. You approve the plan, then you (or your own coding agent) run it. It doesn't just
grade code — it hands you a runnable, reviewed plan to adopt it.
_(An automated builder that runs the plan and opens the PR for you is on the roadmap, not yet shipped.)_

## The philosophy

- **Local-first, pluggable brain** — runs against local Ollama by default (no API bill), or
  OpenAI / OpenRouter via config. Your call, your keys.
- **Built on open source, released to everyone** — MIT. RepoHunter is the reuse-first idea applied to
  itself: assembled from community repos + open APIs, and given back.
- **AI-assisted, human-owned** — Brian directs the work, reviews changes, and owns what ships.
- **Fewer tokens, smaller bill, less carbon** — every token an AI generates burns real energy, and
  regenerating code that already exists is redundant compute for zero new value. Adopting proven code
  means you skip the compute, the API bill, and the energy behind it. The greenest code is the code
  you never regenerate — **reuse, don't re-burn.** *(Coming soon: every adoption shows an estimated
  tokens saved ≈ energy ≈ CO₂ avoided vs. building it yourself — transparent, conservative math.)*

## Quickstart

**Fastest — no clone, one command:**

```bash
uvx --from git+https://github.com/bgorzelic/repohunter@v0.13.1 repohunter scan <owner/repo>
```

Add `--full` to read every eligible top-level document, script, manifest, README and agent instruction file in the returned tree. Add `--json` for machine-readable evidence. Both modes pin downloads to one commit. Quick mode selects up to eight documents and forty instruction files, reading at most 200,000 characters each. Both modes skip files over 300,000 bytes. Check `complete`, `gaps` and `omitted` for provider limits, unreadable files and missing paths. Full scans can take longer and use additional API quota.

The scanner counts one finding per rule and severity per file. High adds 40 points, medium 15 and low 5. Both totals stop at 100. The original `risk` counts every finding. The grouped `distinct_risk` counts each group once. Four matching medium installation examples score 60 raw and 15 grouped. Severity still follows the highest finding. Grouping compares simple standalone HTTPS installer commands in documentation and shell usage comments, treating GitHub raw branch spellings with and without `refs/heads/` alike. It neither fetches nor executes the referenced installer and cannot establish identical content or safety.

**One line, macOS and Linux:**

```bash
curl -fsSL https://repohunter.dev/install.sh | sh
```

**One line, Windows PowerShell:**

```powershell
irm https://repohunter.dev/install.ps1 | iex
```

It looks at what you already have and installs with `uv`, `pipx` or `pip`; with none of them it
installs [uv](https://docs.astral.sh/uv/) first. Then it finds Claude Code, Codex, Gemini CLI,
Cursor and VS Code, offers to connect the ones it found, and offers to run a first check on the
checkout you are in or a repo you name. No sudo. It asks before each choice and connects nothing
unless you say yes. Read them first: [`site/install.sh`](site/install.sh) and
[`site/install.ps1`](site/install.ps1).

The same script straight from this repo, and with every choice made up front:

```bash
curl -fsSL https://raw.githubusercontent.com/bgorzelic/repohunter/main/site/install.sh | sh
```

```bash
curl -fsSL https://repohunter.dev/install.sh | sh -s -- --yes --method uv --connect claude --try .
```

`--method uv|pipx|pip`, `--version X.Y.Z`, `--connect claude,codex,gemini` (or `all`),
`--try owner/repo` (or `.`), `--yes` to ask nothing, `--dry-run` to print the commands and run none.
On Windows the same choices are environment variables set before the command:
`$env:REPOHUNTER_METHOD`, `REPOHUNTER_VERSION`, `REPOHUNTER_CONNECT`, `REPOHUNTER_TRY`,
`REPOHUNTER_YES` and `REPOHUNTER_DRY_RUN`.

**To keep using it — install it properly:**

```bash
uv tool install git+https://github.com/bgorzelic/repohunter@v0.13.1   # or: pipx install git+https://...
repohunter profiles                                            # confirm it's on your PATH
```

**To hack on it:**

```bash
git clone https://github.com/bgorzelic/repohunter
cd repohunter
cp config.example.json config.json      # describe YOUR project + pick your LLM backend
python3 repohunter.py refresh           # build the store from your seed list
python3 repohunter.py serve             # → http://127.0.0.1:8130
```

> Stdlib Python, zero dependencies — every path above works with nothing but Python 3.9+. Default
> brain is a local Ollama model (no API bill); point it at OpenAI/OpenRouter in `config.json` if
> you'd rather.

**Commands:** type `repohunter` on its own for a four-line quick start, or `repohunter help` for
the full list. A repo on its own is enough — `repohunter fastapi/fastapi` runs the check.

- **Short name:** `hunt` is the same command — `hunt fastapi/fastapi`.
- **Manual:** `repohunter man` opens it; `repohunter man --install` makes `man repohunter` work.
- **Slash commands** in Claude Code (after `/plugin install repohunter`) and Gemini CLI
  (after `gemini extensions install https://github.com/bgorzelic/repohunter`):
  `/repohunter:check <repo>`, `/repohunter:scan <repo>`, `/repohunter:map [repo]`,
  `/repohunter:find <need>`, `/repohunter:guard <packages>`.
- **Package-name guard:** `repohunter guard pip install <name>` (or `npm install <name>`) reads the
  registry before anything installs: does the package exist, is the name a near-copy of a popular
  one, is it days old, does installing it run code. It also reads the latest release: under 7 days
  old is a MAYBE that names the version to pin instead, and a days-old release that adds install-time
  code the previous one did not run is a SKIP, the pattern of 2026's hijacked-account npm worms.
  Exit code 0 / 1 / 2 for GO / MAYBE / SKIP, so
  it drops into a hook. Agents get the same check as the `check_package` MCP tool.
- **Not working?** `repohunter doctor` checks Python, git, your GitHub token and network, and
  says how to fix what is missing.

```
repohunter                            quick start: the four things to try first
repohunter <owner/repo>               same as evaluate (a GitHub link works too)
repohunter scan <owner/repo> [--full] safety scan only — prompt-injection, hidden text, leaked secrets
repohunter evaluate <owner/repo>      deep-evaluate: dossier + GO/MAYBE/SKIP
repohunter plan <owner/repo>          draft an integration plan
repohunter decide <owner/repo> approve|reject
repohunter profiles                   list the project lenses in your config
repohunter refresh                    re-evaluate everything in your seed list
repohunter serve                      UI + API on http://127.0.0.1:8130
repohunter explore                    local 3-D map of the repo you are in (files, imports, authorship)
repohunter diligence --repo . -o review.html      offline code due diligence report
repohunter investigate --repo . -o investigation.html   cited review of a checkout
repohunter badge --repo . -o badge.svg            static badge for a private README
repohunter guard pip install <name>   check a package name before it installs
repohunter trending [topic]           recently pushed public repos, by stars
repohunter verify-scope --scope FILE  check a change stayed inside a saved agent scope
repohunter doctor                     check this machine is set up
repohunter man                        the manual
```

Private code: `repohunter scan --repo .` reads a checkout offline, and
`repohunter scan --github-app OWNER/REPO` signs in to GitHub for one run. See
[Private repositories](#private-repositories).

Add `--profile <name>` to any command to evaluate against a different configured project —
`config.example.json` ships a few real ones. One install, several lenses, no re-editing
`config.json` to switch between what you're juggling.

**As an MCP server or Claude Code plugin, instead of the CLI:** see
[`MCP-INSTALL.md`](MCP-INSTALL.md) — `uvx --from git+https://github.com/bgorzelic/repohunter@v0.13.1 repohunter-mcp`, or `/plugin install repohunter` in
Claude Code. Same engine, wired into your agent instead of your terminal.

## Explore any local repository in 3-D

[![Orbit of the RepoHunter file map with importers highlighted](docs/explorer-orbit.gif)](https://repohunter.dev/explorer/?file=repohunter_explorer%2F__init__.py)

The amber arcs show files that import the selected module in snapshot `1103247`.

[Try the interactive public demo](https://repohunter.dev/explorer/) on a pinned
RepoHunter source snapshot. Sort visible files by observed direct importers,
dependencies or line count, and select a file role to filter the map.

```sh
cd your-repo
repohunter explore
```

One command: it maps the Git checkout you are in, picks a free local port, and opens your browser.
Without installing: `uvx --from git+https://github.com/bgorzelic/repohunter@v0.13.1 repohunter explore`.
Use `--repo PATH` for another checkout and `--no-open` to skip the browser. It serves on loopback only.

For a public repository, run `repohunter explore --github https://github.com/bgorzelic/repohunter`
(or `--gitlab https://gitlab.com/group/project` for gitlab.com).
Git downloads a temporary shallow clone of the default branch. **Export evidence** saves the map as
JSON. Open a later snapshot and choose the earlier JSON under **Compare snapshots or repositories**
to see added, changed and removed paths. The file stays in your browser.

**Save a portable 3-D report** and open it directly in a browser.

```sh
repohunter explore --repo . --reuse --json > map.json
repohunter report map.json --format html -o review.html
```

For an offline visual diff, add `--compare earlier.json` to the HTML report command.
Select **Show changes on map** to locate added and changed files. Under **Compare snapshots or repositories**,
inspect each improvement signal and its direct test imports before and after the change.

Choose another map under **Compare snapshots or repositories** to highlight identical files.
Use `--reuse` for both maps to look for shared blocks, including across filenames.
Templates can match too. Review paths and hashes before sharing.
[Explore Git declarations](https://repohunter.dev/explorer/?lens=authorship) to see reported
tool names, model labels and human involvement. These claims are unverified.

The miniature city groups files into role districts and parent-folder neighborhoods. Search reframes
the visible city; selecting a building focuses its static import connections. Choose **For every visible
file** for the full visible graph or **Hide the lines** for the skyline. Flat map is truly top-down.

Start with **Explain this map**, a repository-aware guide for project owners. The highlight views
cover connected files (Blast radius), changed files (Working-tree diff), files to review for
testing (Untested hotspots), and AI markers in Git history. This last view shows which commits
name an AI tool. An unmarked line can still contain AI assistance. A marker cannot identify
the model behind a particular line. The File Inspector shows source locations, hashes, Git status, importers,
dependencies and direct test imports. **Copy Agent Scope** and **Export Worktree Brief** produce
snapshot-bound advisory scopes; they do not enforce permissions or create worktrees.

Connections are drawn for Python with no dependencies, and for TypeScript/JavaScript when a trusted
TypeScript compiler is installed (one inside the mapped repo is only used with
`--trust-repo-typescript`). Rust, Go, Swift, Kotlin and other languages are mapped as files, with
authorship, but without import connections yet, so a mostly-Rust repository shows a city with no lines.
No target application code is executed, and a repository whose own Git config defines filter, diff or
gpg commands is refused instead of mapped. Building height represents
scaled physical line count—not quality, complexity or security. Missing test-import links are not
proof of absent tests. [Read the explorer guide](docs/explorer.md) for setup, limits and static export,
or the [verification matrix](tests/TEST_PLAN.md). Nothing is published by these commands.

### Check a live repository from an MCP client

Set `REPOHUNTER_REPO` to one absolute Git checkout root in a separate MCP server entry.
Ask which files depend on a file, save its suggested edit scope, and verify the changes
against that saved scope. The server keeps the original scope for this session.
[Setup and limits](MCP-INSTALL.md#optional-single-checkout-mode).

### Turn the map into an improvement plan

Open [Improvements](https://repohunter.dev/explorer/#improvements) to review evidence, see the
affected file on the map, and plan or defer a change. Save the report or your plan as Markdown.
From any building, choose **AI task** in the inspector. Add a goal and select **Build**, **Review**
or **Explain**. Copy the assignment to a model you choose or download it with its separate scope
file. RepoHunter does not submit tasks or change your code.

### Check that an agent stayed in scope

Save the JSON from **Copy Agent Scope**, let the agent work, then:

```sh
repohunter verify-scope --scope agent_scope.json
```

It fails if any changed, added or deleted path is outside the scope's `allowed_paths`, or if the code
the scope was built from had already moved. For pull requests there is a GitHub Action,
`bgorzelic/repohunter/actions/verify-scope`, which reads the scope from the base commit so a change
cannot widen its own gate. It checks which paths changed, not what the change does.
[Details](docs/explorer.md#verify-a-change-against-a-saved-scope).

## Roadmap

- More hosts: the CLI, `evaluate_repo` and the explorer read gitlab.com today; self-managed GitLab and other hosts are next
- **Submit your own repo to get it graded** (two-sided)
- Release cadence and trend lines (bus factor, responsiveness and "used by" have shipped)
- **Smart one-click adopt** that auto-detects the agent + OS it's installing into (and falls back to
  instructions when it can't)

## Give back 🐾

RepoHunter is free, and always will be. If it saves you time, please don't buy me a coffee — **do
something better.** I'm a veteran, and I'd rather send that goodwill to those who served on four legs
and two. If RepoHunter helped you, consider a donation to a **veterans / military-working-dog** charity:

- 🐕‍🦺 **[K9s For Warriors](https://k9sforwarriors.org/)** — service dogs for veterans with PTSD
- 🎖️ **[Mission K9 Rescue](https://missionk9rescue.org/)** — rescues and retires military working dogs

_(That's the only "sponsor" button you'll find here.)_

---

<p align="center"><sub>MIT © 2026 Brian Gorzelic · built on open source, given back</sub></p>
