# RepoHunter for experienced engineers: research brief

Date: 2026-12-26. Product baseline: main `0c15642`, version 0.13.1.

## 1. The question

How do we make RepoHunter useful to experienced engineers, rather than people lifting code?

Experienced engineers do two jobs that RepoHunter could serve:

- **Adopt:** decide whether to take on a dependency, and what that commits them to.
- **Change:** understand an unfamiliar codebase well enough to change it safely, or to hand a scoped change to an agent.

Neither job is "find me code to copy". Both are judgment calls the engineer has to defend later, so they need evidence they can cite.

## 2. What experienced engineers check before adopting

There is no single standard; the closest is the OpenSSF Concise Guide. The 2026 practitioner checklists all converge on these checks:

1. **Do we need it?** Can the standard library or an existing dependency do the job? Every dependency adds attack surface.
2. **Identity:** is this the canonical project, or a fork or typosquat? Does the registry name match the linked repository?
3. **Maintenance:** recent releases, more than one maintainer, and how quickly vulnerability reports get answered. Stars are a weak signal.
4. **Known vulnerabilities** in the exact version you will pin. OSV is the usual source.
5. **Transitive footprint:** "a safe library with 40 risky transitive dependencies is a risky library."
6. **License** against how you distribute your product.
7. **Security practice and provenance:** Scorecard results, build provenance and signed releases.
8. **Exit plan:** pin and lock versions, and write a one-page record per dependency covering why you chose it and how you would leave.

Practitioners also name two things that checklists underweight:

- **API stability** is the best predictor of what a dependency costs to carry. "The question is not whether breaking changes will occur but when." Engineers trust libraries with a history of additive, deprecation-first changes.
- **Version conflicts:** a library that other libraries depend on creates `A needs <3`, `B needs >=3` conflicts.

## 3. What changed in 2026

| Change | Why it matters to RepoHunter |
|---|---|
| **Self-propagating npm worms.** In May, the atool maintainer account was used to publish 639 versions in about an hour. In August, a hijacked keyv maintainer account led to 400+ compromised packages. Both spread through stolen tokens and `preinstall` scripts. | A package can turn malicious overnight, so a repository's history no longer proves the published artifact is safe. Engineers now check who published each release, unusual release timing, and install-time scripts that are new between versions. |
| **Dependency cooldowns are now standard.** npm added `min-release-age` (11.10), pnpm added `minimumReleaseAge` (on by default in pnpm 11), and uv added relative `exclude-newer`. | "Is this release old enough to trust?" is now a question engineers ask routinely. RepoHunter has no release-age check. |
| **Slopsquatting.** Agents invent package names and attackers register them. The react-codeshift package reached 237 repositories through agent skills, and research puts nearly 1 in 5 AI-recommended packages as nonexistent. | `repohunter guard` and `check_package` already target this, and it is RepoHunter's strongest point for agent users. |
| **AI tooling itself was compromised.** In March, stolen credentials were used to backdoor the PyPI packages litellm and telnyx. | Engineers now vet MCP servers and agent tooling the same way they vet libraries. |
| **The EU Cyber Resilience Act.** Vulnerability reporting has applied since 11 Sep 2026, and SBOMs are required from 11 Dec 2027, covering at least top-level dependencies. | Teams shipping commercial products need a dependency inventory with evidence. RepoHunter produces no SBOM. |
| **The commercial market.** Snyk and Endor Labs sell reachability analysis (which vulnerable functions your code actually calls), and Socket sells malicious-package behavior detection. | Don't compete on reachability or CVE volume. RepoHunter's opening is in the decision before you adopt, and in the agent workflow. |

## 4. What RepoHunter has today

I verified each item in the code at `0c15642`.

| Need | RepoHunter today | Status |
|---|---|---|
| Should I depend on this repo? | `evaluate`, and the MCP `evaluate_repo`: GO / MAYBE / SKIP verdict, maintenance, license (unknown licenses read as NOASSERTION), bus factor, deps.dev adoption, Scorecard, release and advisory signals, prompt-injection scan of agent config files, fit to your hardware | Strong |
| Does this package name exist, or is it a typosquat? | `guard` and MCP `check_package` (PyPI and npm), including typosquat and lifecycle-script checks | Strong; one of the few tools built into the agent workflow |
| How does this codebase fit together? | `explore` / `diligence`: a map of files with **import edges** (Python and TypeScript AST), per-file `sha256`, and an `excluded` list | Good, but import-level only |
| What depends on this file? | Blast radius: **one hop of static imports**, both directions | Shallow. No call graph, no symbol-level references, no dynamic coupling |
| Who wrote this code? | Authorship: per-file line counts as ai / human / unmarked / bot / unknown, from markers in commit messages; reports shallow clones | Unusual feature and genuinely useful |
| Where is it risky to change? | `untested_hotspot` (a file other files import, with no tests) and the `mocking_tests` list | Partial. **No churn data** |
| Scope what an agent may change | `repohunter.agent-scope.v1`: allowed, read-only and forbidden paths, deny by default, evidence hashes, suggested test; plus `verify-scope` | Strong and distinctive |
| Evidence that survives review | Pinned snapshots, map digests, review receipts, compare reports | Strong |
| Is this release too new? | Not available | **Gap** |
| What changed between two versions of a dependency? | Not available for packages; only between map snapshots of your own repo | **Gap** |
| Transitive dependency tree and SBOM | Not available | **Gap** |
| API stability history | Not available | **Gap** |

The pasted "Principal Architect" draft claims several things RepoHunter doesn't have:
- **"Call graph" and "upstream callers":** RepoHunter has import edges only.
- **"Churn hotspots":** there's no churn signal.
- **"Chat engine":** RepoHunter has no chat layer. The `system prompt` matches in the code are injection-detection patterns.
- **"Connection toggles" and "filter-blindness":** the explorer does have filters, but the map JSON doesn't record which filters are on.

A prompt that asks a model for any of these will get them invented. The super prompt treats them as known blind spots instead.

## 5. Recommendations for the next release

Ranked by value to experienced engineers per unit of effort. Every item is deterministic, so each one is code, not an agent.

1. **Release-age and publisher-change signal in `evaluate` and `check_package`.** Report how old the newest release is, whether the publishing account changed from the previous release, and whether install-time scripts appeared in this version that weren't in the last. Each of these is one registry API call. This directly addresses the 2026 worm pattern. (S)
2. **Version diff for packages: `repohunter diff <pkg> <from> <to>`.** Show new files, new or changed lifecycle scripts, new dependencies, new network or `exec` calls, and new or removed public exports. This is what an engineer actually reads before accepting a Dependabot PR. (M)
3. **API-stability history.** Count major releases per year, breaking changes recorded in the changelog, and the deprecation period. The data is in release notes and tags. This is the signal practitioners rate most predictive and no tool shows it. (M)
4. **Decision record export:** a one-page `DEPENDENCY.md` per adopted dependency, with the verdict, pinned version and hash, license, evidence links, an exit plan and a re-check date. It feeds a CRA inventory and gives reviewers something to approve. (S)
5. **Two-hop blast radius, plus record active filters in exports.** Give import depth 2 with counts, and write the active filters into `agent-scope.v1` so no consumer misses hidden nodes. This fixes the filter-blindness concern for real. (S–M)
6. **Churn signal:** commits per file over 90 days from `git log`, joined with authorship. This gives the "high churn and mostly agent-written" lens honestly. (S)
7. **CycloneDX SBOM export** of the top-level dependencies, with RepoHunter's evidence attached. This is for EU CRA buyers. (M)

**Don't build:**
- **Reachability analysis or a CVE database:** commercial tools already do it, and it's a deep investment.
- **Code generation:** it dilutes the trust position.
- **A chat engine:** the MCP server already puts RepoHunter inside the engineer's agent.

**Positioning line:** RepoHunter is the evidence layer between an engineer, or their agent, and code they didn't write. It answers what you'd be committing to, what a change touches, and what you can't see. Every claim it makes is cited, and anything it can't check is labeled unknown, never presented as safe.

## Sources

- OpenSSF, [Concise Guide for Evaluating Open Source Software](https://best.openssf.org/Concise-Guide-for-Evaluating-Open-Source-Software); [Microsoft Engineering Playbook: Evaluate OSS](https://microsoft.github.io/code-with-engineering-playbook/CI-CD/dev-sec-ops/evaluate-open-source-software/)
- [Forbes: 19 trust signals](https://www.forbes.com/councils/forbestechcouncil/2026/11/05/open-source-dependencies-19-trust-signals-worth-checking/); [safeguard.sh vetting guide](https://safeguard.sh/resources/blog/how-to-vet-a-new-open-source-dependency-before-adding-it); [lionscripts 2026 supply-chain vetting](https://www.lionscripts.com/blog/vet-open-source-software-supply-chain-risks-2026)
- [What You Inherit: dependency management](https://medium.com/@aludanyi/what-you-inherit-on-dependency-management-and-third-party-libraries-685ab2f4c8f2); HN threads on [breaking changes](https://news.ycombinator.com/item?id=24489653) and [Requests](https://news.ycombinator.com/item?id=39505597)
- [Microsoft: ChainDrop worm](https://www.microsoft.com/en-us/security/blog/2026/08/04/chaindrop-supply-chain-compromise-anatomy-self-propagating-worm/); [Unit 42: npm threat landscape](https://unit42.paloaltonetworks.com/monitoring-npm-supply-chain-attacks/); [Aikido: keyv compromise](https://www.aikido.dev/blog/keyv-and-friends-compromised-in-npm-supply-chain-attack)
- [Nesbitt: package managers need to cool down](https://nesbitt.io/2026/03/04/package-managers-need-to-cool-down); [Socket: npm minimumReleaseAge](https://socket.dev/blog/npm-introduces-minimumreleaseage-and-bulk-oidc-configuration)
- [TechTarget: slopsquatting](https://www.techtarget.com/news/Slopsquatting-explained-When-AI-code-turns-malicious/846419/); [CSA: AI agents as supply-chain nodes](https://labs.cloudsecurityalliance.org/research/csa-research-note-ai-agents-software-supply-chain-risk-20260/); [arXiv 2610.09264](https://arxiv.org/pdf/2610.09264)
- [sbomify: CRA SBOM requirements](https://sbomify.com/compliance/eu-cra/); [Wikipedia: Cyber Resilience Act](https://en.wikipedia.org/wiki/Cyber_Resilience_Act)
- [AppSec Santa: Endor Labs alternatives](https://appsecsanta.com/sca-tools/endor-labs-alternatives); [Aikido: Socket alternatives](https://www.aikido.dev/blog/socket-security-alternatives)

Most market figures come from vendor or secondary sources; they are marked as such where used.
