# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: vibe coders and AI-agent builders who are watching their token spend.** They build with
Claude Code, Cursor, Codex and similar agents, often without deep engineering backgrounds, and they
have reached the point of looking for ways to spend fewer tokens and less time. Their agents
regenerate code that already exists as maintained open source, and install packages, skills and MCP
servers nobody checked. They speak in terms of prompts, agents, tokens and "just make it work",
not dependency management.

**Credibility check: experienced developers.** They are not the main buyer, but the page must hold
up to their scrutiny: a real install line, real output, no hype, and agreement with the README.

**Paying: tech leads and agency or small-team owners** who need a repeatable, auditable "can we
adopt this dependency?" check (license and resale risk, safety, stack fit), and who may hire Brian
to audit their dependencies and AI-agent supply chain.

## Product Purpose

Before your AI writes something from scratch, RepoHunter checks whether a good open-source version
already exists, and whether a candidate is safe and sensible to adopt: GO / MAYBE / SKIP with the
reasons (maintenance, license and resale risk, a safety scan, hardware fit, relevance to your
project). Reusing a maintained repo costs one lookup; regenerating it costs tokens, time and new
bugs. Success: a vibe coder installs it into their agent from the first screen and their agent
starts checking before it builds or installs; a team lead finds a clear path to an audit.

## Positioning

Agents default to writing code. RepoHunter makes them look first: find what already exists, judge
it for *your* project and machine, and only then build or adopt. Health scorers answer "is this
repo well maintained?"; RepoHunter answers "should *I* reuse this instead of generating it, and is
it safe to install?" It combines a project-weighted verdict, a hardware fit check, a license and
resale read, and a safety scan of the repo's text and agent config files (prompt injection, hidden
text, piped installs, leaked secrets), and it runs where agents work: MCP server, Claude Code
plugin, CLI.

## Operating Context

- CLI: `repohunter scan | evaluate | plan | trending | report` (Python, stdlib only, MIT).
- MCP server (`repohunter-mcp`) and Claude Code plugin, so an agent can run the check itself.
- Website: browser-only demo scoring repos from public GitHub data; `/r/<owner>/<repo>` shareable
  report page; README badge served by the badge worker (img.repohunter.dev).
- Install today: `uv tool install git+https://github.com/<owner>/repohunter` or `uvx --from git+...`.
  PyPI (`uvx repohunter`) is planned once the repo moves to Brian's GitHub account; until it is
  published, the site must not show a PyPI install line.

## Capabilities and Constraints

- The safety scan ships now. Present it as a real feature, labeled honestly as heuristic checks,
  not a certification (matching the CLI's own output).
- License read ships now; an unidentified license (NOASSERTION) must not produce a GO.
- LLM features are optional (Ollama or the user's key); scoring and scanning need no model.
- Uses the official GitHub API, not scraping.
- Website hosting: Cloudflare Pages, direct upload, project `repohunter`; no automatic deploy
  from git yet.
- Audit and consulting inquiries go to the lead form at gorzelic.net/contact (owner's choice,
  2026-10-04), tagged by source.
- Undecided: PyPI publish date; pricing (none exists; do not invent any).

## Brand Commitments

- Name: RepoHunter. Line: "Reuse, don't reinvent."
- Dragonfly logo (logo.svg is the master; site/logo.svg copies it, site/logo-mark.svg is the header mark, site/logo-live.svg the animated one).
- Voice: plain, direct, honest about limits ("guidance, not a guarantee"). No unprovable
  superlatives, no hype.
- Authorship: built by Brian Gorzelic, AI-assisted. Details belong on /about, not the homepage.
- Credit goes back to the authors of every repo it surfaces.

## Evidence on Hand

- Working CLI, MCP server and plugin with a passing test suite (99 tests, CI on py3.9/3.11/3.12).
- Live demo and report pages; the README badge.
- The downloadable scoring algorithm and published heuristics.
- Absent, must not be fabricated: testimonials, customer logos, case studies, usage numbers,
  star counts worth showing, benchmarks, pricing.

## Product Principles

1. Build for the customer, not the builder: every homepage element earns its place for a vibe coder,
   an agent builder or a paying team; personal story, mission and charity live on /about.
2. Show, don't claim: real output and a copyable install line beat adjectives.
3. Say what it is in one sentence, for one audience at a time.
4. The site agrees with the README and the shipped CLI, always.
5. Honest limits stay visible next to the output.
