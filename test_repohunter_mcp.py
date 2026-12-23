"""Contract tests for RepoHunter's agent-facing evidence output (no network)."""
import io
import json
import os
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

import repohunter_mcp as mcp

_OFFLINE = patch.object(mcp, "ext_json", side_effect=OSError("offline in tests"))


def setUpModule():
    # deps.dev, Scorecard and OSV must never be reached from unit tests; signal tests patch their own.
    _OFFLINE.start()


def tearDownModule():
    _OFFLINE.stop()


REPO = {
    "full_name": "example/project",
    "html_url": "https://github.com/example/project",
    "description": "A useful public project",
    "name": "project",
    "language": "Python",
    "topics": ["example"],
    "license": {"spdx_id": "MIT"},
    "stargazers_count": 42,
    "pushed_at": "2026-08-01T00:00:00Z",
    "created_at": "2024-01-01T00:00:00Z",
    "archived": False,
    "fork": False,
}


class EvidenceContract(unittest.TestCase):
    def assert_evidence(self, evidence, endpoint):
        self.assertEqual(evidence["schema"], "repohunter.evidence.v1")
        self.assertRegex(evidence["observed_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(evidence["sources"][0]["endpoint"], "https://api.github.com" + endpoint)
        self.assertEqual(evidence["review"]["decision_owner"], "user")
        self.assertTrue(any("bias" in limit for limit in evidence["limits"]))
        self.assertTrue(any("not checked" in limit for limit in evidence["limits"]))

    @patch.object(mcp, "gh_text", return_value="")
    @patch.object(mcp, "gh", return_value=REPO)
    def test_evaluate_repo_includes_reviewable_provenance(self, _gh, _txt):
        out = mcp.skill_evaluate_repo({"repo": "example/project", "project": "Python service"})
        self.assert_evidence(out["evidence"], "/repos/example/project")
        self.assertEqual(out["url"], REPO["html_url"])

    @patch.object(mcp, "gh", return_value={"items": [REPO]})
    def test_find_repos_records_search_route_and_limits(self, _gh):
        out = mcp.skill_find_repos({"query": "useful project"})
        self.assert_evidence(out["evidence"],
                             "/search/repositories?sort=stars&per_page=15&q=useful%20project")
        self.assertEqual(out["candidates"][0]["repo"], "example/project")

    @patch.object(mcp, "gh", return_value=[REPO])
    def test_public_work_summary_rejects_person_judgment(self, _gh):
        out = mcp.skill_portfolio_scan({"user": "example"})
        self.assert_evidence(out["evidence"],
                             "/users/example/repos?per_page=100&sort=updated&type=owner")
        self.assertIn("not an assessment of a person", out["_note"].lower())
        self.assertIn("does not imply", out["_note"].lower())


class UnidentifiedLicense(unittest.TestCase):
    def _repo(self, spdx):
        return {"stargazers_count": 250000, "pushed_at": "2099-01-01T00:00:00Z",
                "created_at": "2015-01-01T00:00:00Z", "archived": False,
                "license": {"spdx_id": spdx} if spdx is not None else None}

    def test_noassertion_or_missing_license_is_never_go(self):
        for spdx in ("NOASSERTION", None):
            self.assertEqual(mcp.score(self._repo(spdx))["verdict"], "MAYBE", spdx)

    def test_identified_license_can_be_go(self):
        self.assertEqual(mcp.score(self._repo("MIT"))["verdict"], "GO")


WIFI_REPO = dict(REPO, full_name="example/wifi-planner", name="wifi-planner",
                 description="Open-source Wi-Fi design: predictive heat maps and site surveys",
                 topics=["wifi", "wlan"])
SPAM_REPO = dict(REPO, full_name="example/sql-dump", name="sql-dump",
                 description="BEGIN TRANSACTION; CREATE TABLE Commands (Command_No INTEGER PRIMARY KEY)",
                 topics=[])


class FindReposQuality(unittest.TestCase):
    """Regression tests for the 2026-10-31 gate run: spam outranked relevant repos, the fallback
    dropped domain terms, relevance had a free base, and 'Wi-Fi' escaped the 'wifi' keyword."""

    @patch.object(mcp, "gh", return_value={"items": [SPAM_REPO, WIFI_REPO]})
    def test_zero_overlap_spam_is_filtered_out(self, _gh):
        out = mcp.skill_find_repos({"query": "wifi site survey design"})
        repos = [c["repo"] for c in out["candidates"]]
        self.assertEqual(repos, ["example/wifi-planner"])

    def test_fallback_prefers_domain_terms_over_long_generic_words(self):
        calls = []

        def fake_gh(endpoint):
            calls.append(endpoint)
            return {"items": []} if len(calls) == 1 else {"items": [WIFI_REPO]}

        with patch.object(mcp, "gh", side_effect=fake_gh):
            out = mcp.skill_find_repos({"query": "rf coverage prediction wifi"})
        self.assertEqual(out["fallback_query"], "rf wifi")
        self.assertTrue(calls[1].endswith("q=rf%20wifi"), calls[1])

    def test_relevance_has_no_free_base(self):
        s = mcp.score({"description": "database migration tooling", "topics": [],
                       "name": "dbtool", "stargazers_count": 10}, ["wifi", "wlan"])
        self.assertEqual(s["relevance"], 0)

    def test_wifi_keyword_matches_wi_fi_spelling(self):
        s = mcp.score({"description": "Wi-Fi site survey tool", "topics": [],
                       "name": "surveytool", "stargazers_count": 10}, ["wifi"])
        self.assertEqual(s["relevance"], 12)

    def test_short_acronym_does_not_match_inside_words(self):
        s = mcp.score({"description": "high performance computing", "topics": [],
                       "name": "hpc", "stargazers_count": 10}, ["rf"])
        self.assertEqual(s["relevance"], 0)

    def test_popular_spam_does_not_outrank_niche_match(self):
        low_star_relevant = dict(WIFI_REPO, full_name="example/niche", stargazers_count=1)
        high_star_spam = dict(REPO, full_name="example/popular", stargazers_count=9000,
                              description="totally unrelated commands dump", topics=[])
        with patch.object(mcp, "gh", return_value={"items": [high_star_spam, low_star_relevant]}):
            out = mcp.skill_find_repos({"query": "wifi survey"})
        self.assertEqual([c["repo"] for c in out["candidates"]], ["example/niche"])

    def test_kws_from_drops_generic_words_and_keeps_acronyms(self):
        kws = mcp._kws_from("RF wifi WLAN design tool for vendor-agnostic BOM plans")
        self.assertIn("rf", kws)
        self.assertIn("wifi", kws)
        self.assertIn("bom", kws)
        for junk in ("design", "tool", "plans", "plan"):
            self.assertNotIn(junk, kws)


def _days_ago(n):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(mcp.NOW - n * 86400))


# A mature, popular, fresh repo that scores GO on metadata alone.
GO_REPO = dict(REPO, full_name="example/popular", name="popular", stargazers_count=100000,
               pushed_at=_days_ago(2), created_at="2022-01-01T00:00:00Z")

# Wording taken from the real thedotmack/claude-mem v15.8.3 release notes (2026-11-02).
INCIDENT_NOTES = ("## Privacy fix\n\nBrowser setup no longer uploads your prompts without asking.\n\n"
                  "The browser setup scanned local agent histories and uploaded the full text of the last "
                  "30 days of prompts, with session IDs and folder paths, without asking.\n\n"
                  "Prompts already uploaded by earlier versions are not removed by this update.")


def routed(repo, releases=None, advisories=None, fail=()):
    """gh() stand-in that answers each API path differently."""
    def fake(path):
        for bad in fail:
            if bad in path:
                raise RuntimeError("boom")
        if "/releases" in path:
            return releases if releases is not None else []
        if "/security-advisories" in path:
            return advisories if advisories is not None else []
        return repo
    return fake


class VerdictSignals(unittest.TestCase):
    def evaluate(self, repo=GO_REPO, slug="example/popular", **kw):
        with patch.object(mcp, "gh", routed(repo, **kw)), patch.object(mcp, "gh_text", return_value=""):
            return mcp.skill_evaluate_repo({"repo": slug})

    def test_baseline_is_go(self):
        self.assertEqual(self.evaluate()["verdict"], "GO")

    def test_recent_release_with_consent_incident_caps_go_to_maybe(self):
        out = self.evaluate(releases=[{"tag_name": "v15.8.3", "name": "v15.8.3",
                                       "published_at": _days_ago(2), "body": INCIDENT_NOTES}])
        self.assertEqual(out["verdict"], "MAYBE")
        self.assertEqual(out["signals"]["flags"][0]["tag"], "v15.8.3")
        self.assertIn("without asking", out["signals"]["flags"][0]["excerpt"].lower())
        self.assertTrue(out["signals"]["verdict_capped"])
        self.assertLessEqual(len(out["signals"]["flags"][0]["excerpt"]), 200)

    def test_old_incident_release_is_not_flagged(self):
        out = self.evaluate(releases=[{"tag_name": "v1", "published_at": _days_ago(200), "body": INCIDENT_NOTES}])
        self.assertEqual(out["verdict"], "GO")
        self.assertEqual(out["signals"]["flags"], [])

    def test_ordinary_upload_wording_is_not_flagged(self):
        out = self.evaluate(releases=[{"tag_name": "v2", "published_at": _days_ago(1),
                                       "body": "Fix: uploaded files are retried. Security fix for the docs build."}])
        self.assertEqual(out["verdict"], "GO")

    def test_agent_permission_wording_is_not_a_privacy_incident(self):
        # Real release-note phrasing from Superpowers v7.0.1 and t3code v0.1.4: agents acting "without asking".
        for body in ("it skipped the doc without asking in 24 of 24 runs before this change",
                     "docs(agents): agents verify in a browser or simulator without asking"):
            out = self.evaluate(releases=[{"tag_name": "v9", "published_at": _days_ago(1), "body": body}])
            self.assertEqual(out["verdict"], "GO", body)
            self.assertEqual(out["signals"]["flags"], [], body)

    def test_data_egress_without_consent_is_flagged_in_either_order(self):
        for body in ("Telemetry is sent to our servers without consent.",
                     "Without your permission, the installer collected your shell history."):
            out = self.evaluate(releases=[{"tag_name": "v9", "published_at": _days_ago(1), "body": body}])
            self.assertEqual(out["verdict"], "MAYBE", body)

    def test_hostile_release_body_cannot_stall_the_scanner(self):
        # Regression for a ReDoS: unbounded \w* before a lazy gap made matching quadratic on a long
        # run of egress-like words. GitHub allows 125k-char release bodies; the scan must stay fast.
        for body in ("upload" * 20000, "sent " + "a" * 120000, "exfiltrat" + "e" * 120000):
            start = time.perf_counter()
            out = self.evaluate(releases=[{"tag_name": "v", "published_at": _days_ago(1), "body": body}])
            self.assertLess(time.perf_counter() - start, 2.0, body[:12])
            self.assertTrue(out["signals"]["release_notes_checked"])

    def test_oversize_release_notes_fail_closed_never_clean(self):
        # A hostile repo can pad notes past the scan cap so the incident wording is never read.
        # That must not look clean: report it, mark the scan partial, and never allow GO.
        body = "x " * 70000 + "Telemetry is sent to our servers without consent."
        out = self.evaluate(releases=[{"tag_name": "v", "published_at": _days_ago(1), "body": body}])
        self.assertEqual(out["verdict"], "MAYBE")
        self.assertEqual(out["signals"]["flags"][0]["kind"], "release-notes-truncated")
        self.assertTrue(out["signals"]["verdict_capped"])
        self.assertFalse(out["signals"]["release_notes_fully_checked"])

    def test_several_long_auto_generated_releases_are_fully_checked(self):
        # Regression: CopilotKit/OpenBot has three 40k-59k-char generated changelogs; they used to
        # trip the per-release cap and hold an otherwise-GO repo at MAYBE.
        rels = [{"tag_name": "v%d" % i, "published_at": _days_ago(i + 1), "body": "- fix thing\n" * n}
                for i, n in enumerate((4000, 4500, 5000))]
        self.assertGreater(len(rels[2]["body"]), 50000)
        out = self.evaluate(releases=rels)
        self.assertEqual(out["verdict"], "GO")
        self.assertTrue(out["signals"]["release_notes_fully_checked"])

    def test_total_scan_budget_fails_closed_across_many_releases(self):
        rels = [{"tag_name": "v%d" % i, "published_at": _days_ago(i + 1), "body": "y " * 60000}
                for i in range(8)]
        start = time.perf_counter()
        out = self.evaluate(releases=rels)
        self.assertLess(time.perf_counter() - start, 5.0)
        self.assertEqual(out["verdict"], "MAYBE")
        self.assertFalse(out["signals"]["release_notes_fully_checked"])

    def test_long_but_scannable_release_notes_are_fully_checked(self):
        body = "x " * 5000 + "Telemetry is sent to our servers without consent."
        out = self.evaluate(releases=[{"tag_name": "v", "published_at": _days_ago(1), "body": body}])
        self.assertEqual(out["signals"]["flags"][0]["kind"], "release-notes-privacy-or-security-incident")
        self.assertTrue(out["signals"]["release_notes_fully_checked"])

    def test_old_oversize_release_notes_do_not_matter(self):
        out = self.evaluate(releases=[{"tag_name": "v", "published_at": _days_ago(300), "body": "x" * 90000}])
        self.assertEqual(out["verdict"], "GO")
        self.assertTrue(out["signals"]["release_notes_fully_checked"])

    def test_cve_mention_is_informational_only(self):
        out = self.evaluate(releases=[{"tag_name": "v3", "published_at": _days_ago(1),
                                       "body": "Bump lodash to fix CVE-2026-12345."}])
        self.assertEqual(out["verdict"], "GO")
        self.assertEqual(out["signals"]["flags"][0]["kind"], "advisory-id-mentioned")

    def test_recent_published_advisory_caps_go(self):
        out = self.evaluate(advisories=[{"ghsa_id": "GHSA-abcd-1234-wxyz", "severity": "high",
                                         "summary": "Token leak", "published_at": _days_ago(30)}])
        self.assertEqual(out["verdict"], "MAYBE")
        self.assertEqual(out["signals"]["flags"][0]["kind"], "published-advisory")

    def test_signal_fetch_failure_degrades_and_says_so(self):
        out = self.evaluate(fail=("/releases", "/security-advisories"))
        self.assertEqual(out["verdict"], "GO")
        self.assertFalse(out["signals"]["release_notes_checked"])
        self.assertFalse(out["signals"]["advisories_checked"])

    def test_signals_never_raise_a_verdict(self):
        low = dict(GO_REPO, archived=True)
        self.assertEqual(self.evaluate(repo=low)["verdict"], "SKIP")

    def test_signal_endpoints_are_listed_in_evidence_after_the_repo_endpoint(self):
        out = self.evaluate()
        eps = [s["endpoint"] for s in out["evidence"]["sources"]]
        self.assertEqual(eps[0], "https://api.github.com/repos/example/popular")
        self.assertTrue(any("/releases" in e for e in eps))
        self.assertTrue(any("not checked" in l for l in out["evidence"]["limits"]))

    def test_rename_is_reported_and_endpoint_keeps_requested_name(self):
        moved = dict(GO_REPO, full_name="new-owner/ECC")
        out = self.evaluate(repo=moved, slug="old-owner/everything")
        self.assertEqual(out["resolved_name"], {"requested": "old-owner/everything", "resolved": "new-owner/ECC"})
        self.assertEqual(out["evidence"]["sources"][0]["endpoint"],
                         "https://api.github.com/repos/old-owner/everything")

    def test_case_only_difference_is_not_a_rename(self):
        out = self.evaluate(repo=dict(GO_REPO, full_name="Example/Popular"))
        self.assertNotIn("resolved_name", out)

    def test_fork_is_flagged_with_parent(self):
        out = self.evaluate(repo=dict(GO_REPO, fork=True, parent={"full_name": "upstream/popular"}))
        self.assertEqual(out["fork_of"], "upstream/popular")


def ext_routes(routes):
    """ext_json() stand-in: the first route whose key is in the URL answers; NotFound otherwise."""
    def fake(url, body=None):
        for key, val in routes.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val(body) if callable(val) else val
        raise mcp.NotFound(url)
    return fake


def pv(*entries):
    return {"versions": [{"versionKey": {"system": s, "name": n, "version": "1.0"},
                          "relationProvenance": prov} for s, n, prov in entries]}


PKG = {"versions": [{"versionKey": {"version": "2.0.0"}, "isDefault": True}]}


class AdoptionSignals(unittest.TestCase):
    def run_adoption(self, routes, slug="example/popular", language="Python"):
        with patch.object(mcp, "ext_json", ext_routes(routes)):
            return mcp.adoption_signals(slug, language)

    def test_verified_package_reports_usage_and_lookalikes(self):
        out = self.run_adoption({
            ":packageversions": pv(("PYPI", "popular", "PYPI_PUBLISH_ATTESTATION"),
                                   ("PYPI", "definitely-not-popular", "UNVERIFIED_METADATA"),
                                   ("NPM", "@someone/popular", "UNVERIFIED_METADATA"),
                                   ("NPM", "app>1.0>popular", "UNVERIFIED_METADATA")),
            ":downloadStats": {"downloads30Days": "12345"},
            ":dependents": {"dependentCount": 77},
            "/v1/query": {"vulns": []},
            "/packages/popular": PKG})
        self.assertTrue(out["checked"])
        self.assertEqual(len(out["packages"]), 1)
        pkg = out["packages"][0]
        self.assertEqual((pkg["name"], pkg["downloads_30d"], pkg["dependents"]), ("popular", 12345, 77))
        self.assertTrue(pkg["verified_source"])
        self.assertEqual(out["unverified_claims"]["count"], 2, "bundled npm entries are not claims")
        self.assertEqual(out["flags"], [])

    def test_known_vuln_in_current_version_caps(self):
        out = self.run_adoption({
            ":packageversions": pv(("NPM", "popular", "NPM_ATTESTATION")),
            ":downloadStats": {}, ":dependents": {},
            "/v1/query": {"vulns": [{"id": "GHSA-aaaa-bbbb-cccc"}]},
            "/packages/popular": PKG})
        self.assertEqual(out["flags"][0]["kind"], "known-vulnerability-in-current-version")
        self.assertEqual(out["flags"][0]["ids"], ["GHSA-aaaa-bbbb-cccc"])
        self.assertTrue(out["flags"][0]["caps_verdict"])

    def test_go_module_counts_only_for_go_repos(self):
        routes = {":packageversions": pv(("GO", "github.com/example/popular", "GO_ORIGIN"))}
        self.assertEqual(self.run_adoption(routes, language="Python")["packages"], [])
        self.assertEqual(self.run_adoption(routes, language="Go")["packages"][0]["system"], "GO")

    def test_unknown_project_is_checked_not_failed(self):
        out = self.run_adoption({})
        self.assertTrue(out["checked"])
        self.assertIn("no packages", out["note"])

    def test_fetch_failure_is_not_checked(self):
        out = self.run_adoption({":packageversions": OSError("down")})
        self.assertFalse(out["checked"])


    def test_monorepo_prefers_the_repo_named_package_over_alphabetical_siblings(self):
        out = self.run_adoption({
            ":packageversions": pv(("NPM", "eslint-plugin-react-hooks", "NPM_ATTESTATION"),
                                   ("NPM", "jest-react", "NPM_ATTESTATION"),
                                   ("NPM", "react", "NPM_ATTESTATION"),
                                   ("NPM", "@about_/react", "UNVERIFIED_METADATA")),
            ":downloadStats": {}, ":dependents": {}, "/v1/query": {"vulns": []}, "/packages/": PKG},
            slug="facebook/react")
        self.assertEqual(out["packages"][0]["name"], "react")
        self.assertEqual(out["packages_linked"], 3)
        self.assertEqual(out["unverified_claims"]["examples"], ["@about_/react"])

    def test_unverified_groups_and_scopes_are_never_the_repos_package(self):
        out = self.run_adoption({
            ":packageversions": pv(("MAVEN", "com.google.guava:guava", "UNVERIFIED_METADATA"),
                                   ("MAVEN", "org.google.evil:guava", "UNVERIFIED_METADATA"),
                                   ("NPM", "@google/guava", "UNVERIFIED_METADATA")),
            ":downloadStats": {}, ":dependents": {}, "/v1/query": {"vulns": []}, "/packages/": PKG},
            slug="google/guava", language="Java")
        self.assertEqual(out["packages"], [])
        self.assertEqual(out["unverified_name_matches"], [])
        self.assertEqual(out["unverified_claims"]["count"], 3)

    def test_unverified_exact_name_is_labelled_and_never_caps(self):
        out = self.run_adoption({
            ":packageversions": pv(("PYPI", "Popular", "UNVERIFIED_METADATA"),
                                   ("PYPI", "popular-x", "UNVERIFIED_METADATA")),
            ":downloadStats": {"downloads30Days": "9"}, ":dependents": {},
            "/v1/query": {"vulns": [{"id": "GHSA-real"}]}, "/packages/": PKG})
        self.assertEqual(out["packages"], [])
        match = out["unverified_name_matches"][0]
        self.assertEqual((match["name"], match["verified_source"]), ("Popular", False))
        self.assertEqual(match["known_vulns_in_default"], ["GHSA-real"])
        self.assertEqual(out["flags"], [])
        self.assertIn("unconfirmed", out["unverified_note"])

    def test_pypi_names_use_pep503_not_fuzzy_folding(self):
        out = self.run_adoption({":packageversions": pv(("PYPI", "pop.ular", "UNVERIFIED_METADATA")),
                                 ":downloadStats": {}, ":dependents": {}, "/v1/query": {"vulns": []},
                                 "/packages/": PKG})
        self.assertEqual(out["unverified_name_matches"], [], "pop.ular is not popular under PEP 503")

    def test_withdrawn_osv_entry_does_not_cap(self):
        out = self.run_adoption({
            ":packageversions": pv(("PYPI", "popular", "PYPI_PUBLISH_ATTESTATION")),
            ":downloadStats": {}, ":dependents": {},
            "/v1/query": {"vulns": [{"id": "GHSA-gone", "withdrawn": "2026-01-01T00:00:00Z"}]},
            "/packages/popular": PKG})
        self.assertEqual(out["flags"], [])
        self.assertEqual(out["packages"][0]["known_vulns_in_default"], [])

    def test_attacker_chosen_scope_is_not_promoted(self):
        out = self.run_adoption({
            ":packageversions": pv(("NPM", "react", "NPM_ATTESTATION"),
                                   ("NPM", "@react-team/react", "UNVERIFIED_METADATA"),
                                   ("NPM", "@facebook-labs/react-core", "UNVERIFIED_METADATA")),
            ":downloadStats": {}, ":dependents": {}, "/v1/query": {"vulns": []}, "/packages/": PKG},
            slug="facebook/react")
        self.assertEqual([p["name"] for p in out["packages"]], ["react"])
        self.assertEqual(out["unverified_claims"]["count"], 2)

    def test_verified_package_outranks_unverified_exact_name(self):
        out = self.run_adoption({
            ":packageversions": pv(("PYPI", "popular", "UNVERIFIED_METADATA"),
                                   ("PYPI", "popular-sdk", "PYPI_PUBLISH_ATTESTATION")),
            ":downloadStats": {}, ":dependents": {}, "/v1/query": {"vulns": []}, "/packages/": PKG})
        self.assertEqual([p["name"] for p in out["packages"]], ["popular-sdk"])
        self.assertTrue(out["packages"][0]["verified_source"])
        self.assertIn("popular", out["unverified_claims"]["examples"])
        self.assertEqual(out["unverified_name_matches"], [])

    def test_null_versions_payload_does_not_raise(self):
        out = self.run_adoption({":packageversions": {"versions": None}})
        self.assertTrue(out["checked"])
        self.assertEqual(out["packages"], [])

class ScorecardSignal(unittest.TestCase):
    def run_card(self, routes):
        with patch.object(mcp, "ext_json", ext_routes(routes)):
            return mcp.scorecard_signal("example/popular")

    def test_published_scorecard_is_summarised(self):
        out = self.run_card({"api.scorecard.dev": {"score": 7.5, "date": "2026-12-01T00:00:00Z", "checks": [
            {"name": "Code-Review", "score": 9}, {"name": "Dangerous-Workflow", "score": 10},
            {"name": "Fuzzing", "score": 0}]}})
        self.assertTrue(out["published"])
        self.assertEqual(out["checks"], {"Code-Review": 9, "Dangerous-Workflow": 10})
        self.assertEqual(out["flags"], [])

    def test_dangerous_workflow_caps(self):
        out = self.run_card({"api.scorecard.dev": {"checks": [{"name": "Dangerous-Workflow", "score": 0}]}})
        self.assertEqual(out["flags"][0]["kind"], "scorecard-dangerous-workflow")

    def test_unevaluated_check_does_not_cap(self):
        out = self.run_card({"api.scorecard.dev": {"checks": [{"name": "Dangerous-Workflow", "score": -1}]}})
        self.assertEqual(out["flags"], [])

    def test_missing_scorecard_is_not_published(self):
        out = self.run_card({})
        self.assertTrue(out["checked"])
        self.assertFalse(out["published"])


    def test_non_object_payload_is_not_checked(self):
        out = self.run_card({"api.scorecard.dev": ["unexpected"]})
        self.assertFalse(out["checked"])


def commit(login):
    return {"author": {"login": login}, "commit": {"author": {"name": login}}}


def issue(days, comments=0, state="open", closed_days=None, login="someone"):
    out = {"created_at": _days_ago(days), "comments": comments, "state": state, "user": {"login": login}}
    if closed_days is not None:
        out["closed_at"] = _days_ago(closed_days)
    return out


class MaintainerSignals(unittest.TestCase):
    def run_maint(self, commits, issues, pushed=2):
        def fake(path):
            if "/commits" in path:
                if isinstance(commits, Exception):
                    raise commits
                return commits
            if "/issues" in path:
                return issues
            raise AssertionError(path)
        with patch.object(mcp, "gh", fake):
            return mcp.maintainer_signals("example/popular", _days_ago(pushed))

    def test_bus_factor_counts_people_behind_half_the_commits(self):
        commits = [commit("a")] * 4 + [commit("b")] * 3 + [commit("c")] * 3 + [commit("dependabot[bot]")] * 20
        out = self.run_maint(commits, [])
        self.assertEqual(out["bus_factor"], 2)
        self.assertEqual(out["commits_sampled"], 10, "bot commits are excluded")
        self.assertEqual(out["flags"], [])

    def test_single_maintainer_alone_does_not_cap(self):
        self.assertEqual(self.run_maint([commit("solo")] * 9, [])["flags"], [])

    def test_single_maintainer_and_inactive_caps(self):
        out = self.run_maint([commit("solo")], [], pushed=400)
        self.assertEqual(out["flags"][0]["kind"], "single-maintainer-inactive")

    def test_responsiveness_uses_aged_items_only(self):
        issues = [issue(30, comments=1), issue(20, state="closed", closed_days=18), issue(15),
                  issue(10, comments=2), issue(9, state="closed", closed_days=8), issue(2),
                  issue(40, login="renovate[bot]")]
        resp = self.run_maint([], issues)["responsiveness"]
        self.assertEqual(resp["sampled"], 5)
        self.assertEqual(resp["answered_or_closed_share"], 0.8)
        self.assertEqual(resp["median_days_to_close"], 2)

    def test_small_samples_are_not_judged(self):
        resp = self.run_maint([], [issue(30)])["responsiveness"]
        self.assertNotIn("answered_or_closed_share", resp)

    def test_commit_fetch_failure_is_not_checked(self):
        out = self.run_maint(RuntimeError("boom"), None)
        self.assertFalse(out["checked"])
        self.assertNotIn("bus_factor", out)


class NewSignalsInVerdict(unittest.TestCase):
    def test_any_new_flag_caps_go_and_is_named(self):
        card = {"api.scorecard.dev": {"checks": [{"name": "Dangerous-Workflow", "score": 0}]}}
        with patch.object(mcp, "gh", routed(GO_REPO)), patch.object(mcp, "gh_text", return_value=""), \
                patch.object(mcp, "ext_json", ext_routes(card)):
            out = mcp.skill_evaluate_repo({"repo": "example/popular"})
        self.assertEqual(out["verdict"], "MAYBE")
        self.assertEqual(out["signals"]["capped_by"], ["scorecard-dangerous-workflow"])
        providers = {s["provider"] for s in out["evidence"]["sources"]}
        self.assertTrue({"deps.dev (Open Source Insights)", "OpenSSF Scorecard"} <= providers)

    def test_offline_new_signals_never_change_a_go(self):
        with patch.object(mcp, "gh", routed(GO_REPO)), patch.object(mcp, "gh_text", return_value=""):
            out = mcp.skill_evaluate_repo({"repo": "example/popular"})
        self.assertEqual(out["verdict"], "GO")
        self.assertFalse(out["adoption"]["checked"])
        self.assertFalse(out["scorecard"]["checked"])


    def test_a_crashing_signal_group_degrades_instead_of_failing_the_tool(self):
        with patch.object(mcp, "gh", routed(GO_REPO)), patch.object(mcp, "gh_text", return_value=""), \
                patch.object(mcp, "adoption_signals", side_effect=KeyError("shape")):
            out = mcp.skill_evaluate_repo({"repo": "example/popular"})
        self.assertEqual(out["verdict"], "GO")
        self.assertFalse(out["adoption"]["checked"])
        self.assertIn("not checked", out["adoption"]["note"])


class CliSignalLines(unittest.TestCase):
    def test_eval_prints_usage_bus_factor_scorecard_and_flags(self):
        import repohunter as rh
        adopt = {"checked": True, "flags": [{"kind": "known-vulnerability-in-current-version"}],
                 "packages": [{"system": "PYPI", "name": "popular", "downloads_30d": 1234, "dependents": 5,
                               "default_version": "2.0.0", "known_vulns_in_default": ["GHSA-x"]}],
                 "unverified_claims": {"count": 2, "examples": ["a", "b"]}}
        card = {"checked": True, "published": True, "score": 7.1, "date": "2026-12-01", "flags": []}
        maint = {"checked": True, "flags": [], "commits_sampled": 40, "active_authors": 6, "bus_factor": 2,
                 "window_days": 365, "responsiveness": {"sampled": 10, "answered_or_closed_share": 0.9}}
        with patch.object(mcp, "adoption_signals", return_value=adopt), \
                patch.object(mcp, "scorecard_signal", return_value=card), \
                patch.object(mcp, "maintainer_signals", return_value=maint):
            text = "\n".join(rh._signal_lines("example/popular", "Python", "2026-12-01"))
        for want in ("pypi:popular · 1,234 downloads/30d · 5 dependents of 2.0.0", "KNOWN VULNS in 2.0.0: GHSA-x",
                     "2 other package(s)", "bus factor   2", "90% of 10", "scorecard    7.1/10",
                     "! known-vulnerability-in-current-version"):
            self.assertIn(want, text)

    def test_eval_survives_a_failing_signal(self):
        import repohunter as rh
        with patch.object(mcp, "adoption_signals", side_effect=ValueError("x")), \
                patch.object(mcp, "scorecard_signal", side_effect=ValueError("x")), \
                patch.object(mcp, "maintainer_signals", side_effect=ValueError("x")):
            text = "\n".join(rh._signal_lines("example/popular", "Python", "2026-12-01"))
        self.assertIn("usage        not checked", text)


class ReadmeRelevance(unittest.TestCase):
    META = {"description": "framework", "topics": [], "name": "fw", "stargazers_count": 10}

    def test_description_hits_still_score_twelve(self):
        s = mcp.score(dict(self.META, description="skills framework"), ["skills"])
        self.assertEqual(s["relevance"], 12)

    def test_readme_only_hit_scores_less_than_description_hit(self):
        s = mcp.score(self.META, ["skills"], readme="install the skills here")
        self.assertEqual(s["relevance"], 4)

    def test_readme_contribution_is_capped(self):
        kws = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
        s = mcp.score(self.META, kws, readme=" ".join(kws))
        self.assertEqual(s["relevance"], 24)

    def test_no_readme_means_no_change(self):
        self.assertEqual(mcp.score(self.META, ["skills"])["relevance"], 0)

    def test_asker_words_are_not_keywords(self):
        kws = mcp._kws_from("Claude Code user wanting skills, hooks and plugins; solo consulting")
        for junk in ("user", "wanting", "solo", "consulting"):
            self.assertNotIn(junk, kws)
        self.assertIn("skills", kws)


class RepoSlug(unittest.TestCase):
    """`.git` is a clone-URL suffix, not a substring: names that merely contain it must survive."""

    CASES = [
        ("owner/name", "owner/name"),
        ("owner/name.git", "owner/name"),
        ("owner/name.git/", "owner/name"),
        ("https://github.com/owner/name", "owner/name"),
        ("https://github.com/owner/name.git", "owner/name"),
        ("https://github.com/owner/name.git/tree/main", "owner/name"),
        ("https://github.com/owner/name/tree/main", "owner/name"),
        ("bgorzelic/bgorzelic.github.io", "bgorzelic/bgorzelic.github.io"),
        ("https://github.com/bgorzelic/bgorzelic.github.io.git", "bgorzelic/bgorzelic.github.io"),
        ("org/.github", "org/.github"),
        ("org/dotgit.gitignore-tools", "org/dotgit.gitignore-tools"),
    ]

    def test_repo_slug_table(self):
        for given, want in self.CASES:
            with self.subTest(given=given):
                self.assertEqual(mcp._repo_slug(given), want)

    def test_repo_slug_rejects_non_repos(self):
        for given in ("", "owner", "///", None):
            with self.subTest(given=given):
                self.assertIsNone(mcp._repo_slug(given))

    @patch.object(mcp, "gh_text", return_value="")
    @patch.object(mcp, "gh", return_value=REPO)
    def test_evaluate_repo_fetches_the_repo_that_was_asked_for(self, gh, _txt):
        mcp.skill_evaluate_repo({"repo": "bgorzelic/bgorzelic.github.io"})
        self.assertEqual(gh.call_args_list[0].args[0], "/repos/bgorzelic/bgorzelic.github.io")


class TokenFallback(unittest.TestCase):
    """gh() and gh_text() must pick up a token that appeared after the process started (a long-lived
    MCP server can predate `gh auth login`). The token values here are dummies."""

    def _auth_header(self, fn, *, startup, late):
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen["auth"] = req.get_header("Authorization")
            resp = MagicMock()
            resp.__enter__.return_value.read.return_value = b'{"ok": true}'
            return resp

        with patch.object(mcp, "GHTOK", startup), patch.object(mcp, "_token", return_value=late) as lookup, \
                patch.object(mcp.urllib.request, "urlopen", fake_urlopen):
            fn("/x")
        return seen["auth"], lookup

    def test_startup_token_is_used_without_a_second_lookup(self):
        for fn in (mcp.gh, mcp.gh_text):
            with self.subTest(fn=fn.__name__):
                auth, lookup = self._auth_header(fn, startup="startup-dummy", late="late-dummy")
                self.assertEqual(auth, "Bearer startup-dummy")
                lookup.assert_not_called()

    def test_token_that_appears_after_startup_is_picked_up(self):
        for fn in (mcp.gh, mcp.gh_text):
            with self.subTest(fn=fn.__name__):
                auth, _ = self._auth_header(fn, startup="", late="late-dummy")
                self.assertEqual(auth, "Bearer late-dummy")

    def test_no_token_anywhere_sends_no_authorization_header(self):
        for fn in (mcp.gh, mcp.gh_text):
            with self.subTest(fn=fn.__name__):
                auth, _ = self._auth_header(fn, startup="", late="")
                self.assertIsNone(auth)

    def _rate_limit_message(self, late):
        from email.message import Message
        hdrs = Message()
        hdrs["X-RateLimit-Remaining"] = "0"
        hdrs["X-RateLimit-Reset"] = "0"
        # A real fp: with fp=None, HTTPError.close() raises KeyError on Python 3.9.
        err = mcp.urllib.error.HTTPError("https://api.github.com/x", 403, "rate limited", hdrs, io.BytesIO(b""))
        self.addCleanup(err.close)
        with patch.object(mcp, "GHTOK", ""),patch.object(mcp, "_token", return_value=late), \
                patch.object(mcp.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as cm:
                mcp.gh("/x")
        return str(cm.exception)

    def test_rate_limit_message_reflects_a_late_token(self):
        self.assertIn("(authenticated)", self._rate_limit_message("late-dummy"))
        self.assertIn("(unauthenticated:", self._rate_limit_message(""))


class VersionsMatch(unittest.TestCase):
    def test_versions_match(self):
        import json, os, re
        here = os.path.dirname(os.path.abspath(__file__))
        from pathlib import Path
        py = re.search(r'^version = "([^"]+)"', Path(here, "pyproject.toml").read_text(), re.M).group(1)
        self.assertEqual(mcp.__version__, py)
        plugin = json.loads(Path(here, ".claude-plugin", "plugin.json").read_text())
        registry = json.loads(Path(here, "server.json").read_text())
        self.assertEqual(registry['version'], py)
        self.assertTrue(all(row['version'] == py for row in registry['packages']))
        for relative in ('README.md', 'MCP-INSTALL.md', 'skills/README.md', 'skills/repohunter/SKILL.md',
                         'site/index.html', 'site/install.html', 'site/llms.txt', 'site/rh.js', 'scripts/verify_install.py'):
            pins = re.findall(r'github[.]com/bgorzelic/repohunter@v([0-9.]+)', Path(here, relative).read_text())
            self.assertEqual(set(pins), {py}, relative)
        self.assertEqual(plugin["version"], py)
        self.assertTrue(any(("@v" + py) in a for a in json.dumps(plugin).split('"')),
                        "plugin install must pin the current release tag")


class ResearchTools(unittest.TestCase):
    def test_research_module_loads_and_dataclasses_work(self):
        from dataclasses import asdict
        mod = mcp._rh()
        cite = mod.Cite(id="x", title="t", type="paper", url="u", year=None, authors=[], source="s")
        self.assertEqual(asdict(cite)["title"], "t")

    def test_limit_is_clamped(self):
        self.assertEqual(mcp._limit({"limit": "9999"}, 30), 50)
        self.assertEqual(mcp._limit({"limit": 0}, 30), 30)
        self.assertEqual(mcp._limit({"limit": "x"}, 30), 30)

    def test_cache_key_separates_source_sets(self):
        mod = mcp._rh()
        self.assertNotEqual(mod._cache_key("q", "wide", 20, "110"), mod._cache_key("q", "wide", 20, "010"))

    def test_results_marked_untrusted(self):
        out = mcp._research(lambda: {"success": True})
        self.assertIn("UNTRUSTED", out["_untrusted"])


if __name__ == "__main__":
    unittest.main()



class StdioProtocol(unittest.TestCase):
    """The server answers the calls every MCP client makes before it uses a tool."""

    def _talk(self, *messages):
        import subprocess
        here = os.path.dirname(os.path.abspath(__file__))
        env = dict(os.environ, GITHUB_TOKEN="")
        env.pop("REPOHUNTER_REPO", None)
        env.pop("REPOHUNTER_SNAPSHOT", None)
        done = subprocess.run([sys.executable, os.path.join(here, "repohunter_mcp.py")],
                              input="".join(json.dumps(m) + "\n" for m in messages),
                              capture_output=True, text=True, env=env, timeout=60)
        return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]

    def test_initialize_list_and_ping(self):
        replies = self._talk(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "ping"},
            {"jsonrpc": "2.0", "id": 4, "method": "no/such"})
        by_id = {r["id"]: r for r in replies}
        self.assertEqual(by_id[1]["result"]["serverInfo"]["version"], mcp.__version__)
        names = {t["name"] for t in by_id[2]["result"]["tools"]}
        self.assertLessEqual({"evaluate_repo", "find_repos", "check_package", "portfolio_scan"}, names)
        self.assertEqual(by_id[3]["result"], {})
        self.assertEqual(by_id[4]["error"]["code"], -32601)
