# RepoHunter: first-time-user review

You are reviewing RepoHunter for someone who has never used it. The audience is a capable person who is not a security engineer and has never heard of RepoHunter. Typical readers: a solo founder who "vibe codes" with an AI assistant, a developer choosing a library, or a manager asked "is this open-source project safe to use?"

Your job is to find where RepoHunter stops making sense to that person, and to propose how to make it simpler. Be blunt. Praise is not useful here.

## What to look at

1. **Website:** https://repohunter.dev
   - Start at the homepage. Then visit /start, /install, /scoring, /compare, /trending, /learn and /about.
   - Open the explorer at /explorer/, plus the demo links /explorer/?workbench=demo and /explorer/?cycle=demo.
2. **Code and docs:** https://github.com/bgorzelic/repohunter
   - Read `README.md`, `MCP-INSTALL.md` and `docs/explorer.md`.
   - Run `repohunter --help` if you can; otherwise read the `USAGE` text in `repohunter.py`.
   - Read the explorer UI in `repohunter_explorer/static/` (`index.html`, `app.js`, `control.js`, `review.js`, `diligence.js`).

If you can't open a page or file, say so; don't guess at its content.

## What RepoHunter is, as the authors see it

RepoHunter checks an open-source repository before you depend on it. It reports whether the repo is maintained, what its license allows, whether it carries prompt-injection or piped-install risks, and whether it fits your machine. The result is a GO, MAYBE or SKIP verdict. It runs as a CLI, as an MCP server for AI coding agents, and as a website. It also has a 3-D "explorer" that maps a codebase's files and the evidence behind each finding.

Check whether a newcomer would reach that understanding on their own, and how quickly.

## Known concern: there is too much surface

As of this review, the product has:
- **About 25 CLI commands:** evaluate, scan, plan, decide, refresh, explore, diligence, investigate, workbench, recheck, guard, doctor, badge, trending, report, serve, verify-scope, ingest-video, profiles, man and others.
- **About 37 website pages**, many of them educational articles.
- **An explorer with many panels and actions:** 3-D map, Flat map, Orbit, Improvements, Improvement workbench (Review the queue / Assign parallel tasks / Prepare and watch), Due diligence, Buyer brief, AI assignment, Agent Scope, Worktree Brief, Compare snapshots, Export evidence, Private HTML, Print/PDF, test receipts and more.

The owner suspects the interface is too complex and wants it simpler. Test that suspicion; don't just assume it.

## Tasks

### 1. The five-second test
For the homepage and for the explorer's first screen, answer:
- What would a newcomer think this product does?
- Who would they think it is for?
- What would they think they should click first?

Then compare those answers with what the product actually does.

### 2. Walk the main job
The main job is: "I found a GitHub repo. Is it safe and sensible to use?"
- Walk it as a newcomer three ways: on the website, with the CLI, and through an AI agent over MCP.
- Count the steps, the decisions and the unexplained terms on each path.
- Note every point where you would stall or give up.

### 3. Jargon list
List every term a non-expert would not understand. Include the page or file each appears in, and a plain-English replacement. Examples to check: bus factor, SPDX, NOASSERTION, MCP, Scorecard, deps.dev, provenance, fingerprint, digest, worktree, agent scope, receipt, verdict contract, self-reported.

### 4. Cut, merge, hide
For every CLI command, explorer panel and website page, give one verdict:
- **Keep visible:** core to the main job.
- **Merge:** name what it should merge with.
- **Move to Advanced:** useful, but not on first contact.
- **Remove:** no clear reason to exist.

Give one line of reasoning per item. Aim for a first-contact surface of at most 3 commands, 1 explorer view and 5 site pages.

### 5. Errors and empty states
Find messages that a newcomer would hit, especially "not checked", "unknown", "MAYBE" and missing-token messages. Say whether each one tells the user what happened and what to do next. Propose a rewrite for the worst five.

### 6. Consistency
Flag the same concept appearing under different names across the site, the CLI, MCP output and the explorer. Also flag numbers or claims that disagree between pages.

### 7. Trust
RepoHunter is a safety tool, so the user must believe its verdicts. Flag anything that feels like hype, any claims the product can't back, and any place where "unknown" might be read as "safe".

## Output format

1. **Summary.** Five sentences or fewer: does a newcomer get it, and what is the single biggest problem?
2. **Top 10 fixes,** ranked by impact on a newcomer. Each fix needs:
   - the problem, with the exact location (URL or file path and line);
   - who it hurts;
   - the change;
   - effort (S, M or L).
3. **Simplified product map:** the proposed first-contact surface (commands, explorer view, pages) and what moves to Advanced.
4. **Jargon table:** term · where · plain replacement.
5. **Rewrites:** before/after copy for the homepage hero, the explorer's first screen, and the five worst messages.
6. **Things you couldn't check,** and why.

## Rules
- Quote the exact text you're criticizing, and give its URL or file path.
- Prefer removing or hiding things over adding more explanation.
- Don't propose new features unless they replace two or more existing ones.
- Don't rewrite code. Point to the file and describe the change.
- If something already works well for a newcomer, say so in one line and move on.
