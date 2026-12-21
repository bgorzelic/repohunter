---
name: check-before-you-build
description: Check an open-source repository or a package name before recommending, installing or building on it. Use when the user asks whether a GitHub project is any good, which of several libraries to pick, or is about to run a pip or npm install.
---

# Check before you build

Use the RepoHunter tools before you recommend code the user did not write.

1. A GitHub repository the user names or you are about to suggest: call `check_repo`.
2. Two or three candidates for the same job: call `compare_repos` once with all of them.
3. A `pip install` or `npm install` you are about to suggest: call `check_package` for each
   package name first. Leave `registry` out if you do not know which registry it is on.

## Reading the answer

- `GO`: fine to build on. `MAYBE`: usable, say what to check first. `SKIP`: do not use it; offer
  another option.
- Give the verdict together with its reasons: the score parts for a repository, the `reasons` list
  for a package.
- A package result with `"exists": false` means the name is not on that registry. Do not suggest
  installing it. If `lookalike` names a well-known package, ask whether the user meant that one.
- A result with `"checked": false`, or a repository result with `"found": false`, was not checked.
  Say that it could not be checked. Never present it as a pass.

## Limits to state

The verdict is a quick read of public metadata: stars, recent activity, licence, age, and the
registry record. It is not a security audit and does not read the source code. For that, point the
user to the local tool at https://repohunter.dev/install, which scans and maps a repository on
their own machine.
