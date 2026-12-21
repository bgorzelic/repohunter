---
description: Check package names before installing: exists, lookalike, age, install scripts
argument-hint: "<package names, or the install line>"
---

Check these package names before anything is installed: $ARGUMENTS

If the RepoHunter MCP server is connected, call `check_package` once per name with its registry
(pypi or npm). Otherwise run `repohunter guard $ARGUMENTS` in the terminal; a pasted install line
such as "pip install requests" works as it is.

Report one line per package: GO, MAYBE or SKIP, and the reason. Do not install anything marked
SKIP. For MAYBE, say what to look at and let the user decide. A package that does not exist may be
an invented name: say so, and suggest the real one if the tool names it.
