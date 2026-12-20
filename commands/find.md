---
description: Find reuse candidates for a need
argument-hint: "<what you need, in a few words>"
---

Find open-source projects that already do this: $ARGUMENTS

If the RepoHunter MCP server is connected, call `find_repos` with that need, then `evaluate_repo`
on the best candidate. Otherwise run `repohunter trending "$ARGUMENTS"` in the terminal and then
`repohunter evaluate` on the best one.

Report up to three candidates with a verdict for the top one. If the best is a MAYBE on a thin
repo, say that writing the few lines is the better call.
