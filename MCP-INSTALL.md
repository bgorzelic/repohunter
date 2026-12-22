# Install the RepoHunter MCP server

RepoHunter is an **MCP server** — a set of skills your AI coding agent can call *before* it adopts a
repo. It runs **locally, on your machine** (free, private, your token never leaves your box). Stdlib
Python — no dependencies.

**Skills:** `evaluate_repo` (should I reuse this? real stats + score + resource-fit + GO/MAYBE/SKIP) ·
`find_repos` (reuse candidates for a need) · `portfolio_scan` (a user/org's public work as facts) ·
`check_package` (is this pip/npm package name real, a lookalike, brand new, or running code on install).

> There is **no `curl | bash`** here — that's an insecure pattern (and one RepoHunter itself flags).
> It's a normal MCP server: point your client at it with a small config block.

## The fastest path: install the plugin

In Claude Code, this repo serves as its own marketplace and ships the server **and** the
skills that teach an agent to use it:

```
/plugin marketplace add bgorzelic/repohunter
/plugin install repohunter
```

Everything below is for wiring the server up by hand, or for other agents.

## The command

```
uvx --from git+https://github.com/bgorzelic/repohunter@v0.11.1 repohunter-mcp
```

Or run it straight from a clone (works today):
```
python3 /path/to/repohunter/repohunter_mcp.py
```

Optional: set `GITHUB_TOKEN` in the `env` for higher rate limits / private-repo reads. It stays on your
machine and is passed straight to GitHub — RepoHunter never transmits or stores it.

`evaluate_repo` (and the CLI's `evaluate`, `scan`, `plan` and `decide`) also accepts gitlab.com project URLs, including nested groups
(`https://gitlab.com/group/subgroup/project`). Without a token GitLab hides whether a project is archived,
so the verdict is held at MAYBE; set `GITLAB_TOKEN` to read it. GitLab has no per-project advisory feed,
so advisories are reported as not checked.

## Add it to your agent (copy-paste)

The config block is the same everywhere — just the file it goes in differs.

```json
{
  "mcpServers": {
    "repohunter": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/bgorzelic/repohunter@v0.11.1", "repohunter-mcp"],
      "env": { "GITHUB_TOKEN": "" }
    }
  }
}
```

From a clone instead, swap the command:
```json
{ "command": "python3", "args": ["/absolute/path/to/repohunter_mcp.py"], "env": { "GITHUB_TOKEN": "" } }
```

Where that block goes, per client:
- **Claude Desktop** — Settings → Developer → Edit Config (`claude_desktop_config.json`).
- **Claude Code** — `claude mcp add repohunter -- uvx --from git+https://github.com/bgorzelic/repohunter@v0.11.1 repohunter-mcp`, or a project `.mcp.json`.
- **Cursor** — Settings → MCP → Add, or `.cursor/mcp.json`.
- **Cline / Roo** — the MCP Servers panel → Configure.
- **Windsurf** — Settings → Cascade → MCP (`mcp_config.json`).
- **VS Code** — `.vscode/mcp.json`.
- **Zed** — `settings.json` → `context_servers`.
- **Goose** — Settings → Extensions → Add (command-line extension).

## Run it in a container (optional)

RepoHunter is zero-dependency stdlib Python, so `uvx` is simpler — but if you prefer container
isolation (or found it via the Docker MCP Catalog):
```
docker build -t repohunter-mcp .
```
Then point your client at `docker run -i --rm repohunter-mcp` instead of `uvx --from git+https://github.com/bgorzelic/repohunter@v0.11.1 repohunter-mcp`. MCP
speaks over stdio, so there are no ports to expose.

## Give your agent the *reflex*, not just the tools

The server above is the toolset. To make your agent reach for RepoHunter **on its own** — before it
installs a dependency or clones a repo — install the **Skill** too: see [`skills/README.md`](skills/README.md).
One server + one skill = the reuse-first reflex in Claude Code, Codex, Gemini, or any agent.

## Verify it works
```
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 | python3 repohunter_mcp.py
```
You should see the server info and the three skills.

### Optional single-checkout mode

Set `REPOHUNTER_REPO` to the absolute root of one local Git checkout when starting
`repohunter-mcp`. Use a separate server entry for this mode. Leave
`REPOHUNTER_SNAPSHOT` unset. A conflicting or invalid selection stops startup.
This mode disables Git network transports and skips GitHub token lookup.
Use a standalone checkout or a linked worktree with its original metadata. Checkouts that
borrow objects through Git alternates are refused. Repo-local remote commands, credential
helpers and partial-clone settings also prevent startup. If these settings appear later,
the tools return `unsafe_git_config`. Use a standalone full clone in that case.

This mode lists only three tools. The client cannot provide a different repository path.

1. Call `get_blast_radius` with a repository-relative `file_path` and optionally `depth` from 1 to 3.
2. Call `agent_scope` with the same `file_path` before editing. To detect changes between calls,
   pass the previous response's `provenance.map_hash` as `expected_digest`.
3. Call `verify_scope` with the returned `scope_id`. The server compares the working tree
   to the saved scope. It keeps the most recent 32 scopes in memory until restart.

Every call re-checks that the checkout root is unchanged and refuses unsafe Git
configuration such as content filters. The first two tools rebuild the map on each
request. Large checkouts may take time.
Paths and metadata can be visible to your MCP client. A scope is advisory and does
not enforce permissions. Inspect the verification report for excluded and unverifiable files.
