"""Package-name guard and the doctor command. No network: the registry is a fake."""
import contextlib
import io
import time
import unittest

import repohunter as rh
import repohunter_guard as guard


def iso(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - days_ago * 86400))


def pypi_doc(name, days_ago=4000, wheel=True):
    kind = "bdist_wheel" if wheel else "sdist"
    return {"info": {"name": name, "version": "1.0"}, "urls": [{"packagetype": kind}],
            "releases": {"1.0": [{"upload_time_iso_8601": iso(days_ago), "packagetype": kind}]}}


def npm_doc(name, days_ago=4000, scripts=None, versions=True):
    return {"name": name, "dist-tags": {"latest": "1.0.0"},
            "time": {"created": iso(days_ago), "1.0.0": iso(days_ago)},
            "versions": {"1.0.0": {"scripts": scripts or {}}} if versions else {}}


def npm_history(name, releases):
    """releases: [(version, days_ago, scripts, publisher)], oldest first; the last is latest."""
    doc = {"name": name, "dist-tags": {"latest": releases[-1][0]}, "versions": {},
           "time": {"created": iso(releases[0][1])}}
    for version, days_ago, scripts, who in releases:
        doc["time"][version] = iso(days_ago)
        doc["versions"][version] = {"scripts": scripts or {}, "_npmUser": {"name": who}}
    return doc


def pypi_history(name, releases):
    """releases: [(version, days_ago, wheel)], oldest first; the last is latest."""
    doc = {"info": {"name": name, "version": releases[-1][0]}, "releases": {}}
    for version, days_ago, wheel in releases:
        files = [{"upload_time_iso_8601": iso(days_ago), "packagetype": "sdist"}]
        if wheel:
            files.append({"upload_time_iso_8601": iso(days_ago), "packagetype": "bdist_wheel"})
        doc["releases"][version] = files
    doc["urls"] = doc["releases"][releases[-1][0]]
    return doc


def registry(docs, fail=()):
    def fetch(url):
        name = url.rsplit("/", 2)[-2] if url.endswith("/json") else url.rsplit("/", 1)[-1]
        if name in fail:
            raise OSError("network down")
        if name not in docs:
            raise guard.NotFound(url)
        return docs[name]
    return fetch


class Verdicts(unittest.TestCase):
    def test_old_plain_package_is_go(self):
        r = guard.check_package("pypi", "requests", registry({"requests": pypi_doc("requests")}))
        self.assertEqual((r["verdict"], r["exists"], r["checked"]), ("GO", True, True))

    def test_missing_package_is_skip_and_names_the_real_one(self):
        r = guard.check_package("pypi", "reqeusts", registry({}))
        self.assertEqual((r["verdict"], r["exists"]), ("SKIP", False))
        self.assertIn("requests", " ".join(r["reasons"]))

    def test_registry_failure_is_never_clean(self):
        r = guard.check_package("npm", "left-pad", registry({}, fail={"left-pad"}))
        self.assertFalse(r["checked"])
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertIn("not a clean result", " ".join(r["reasons"]))

    def test_young_lookalike_is_skip_old_lookalike_is_maybe(self):
        young = guard.check_package("npm", "lodahs", registry({"lodahs": npm_doc("lodahs", 20)}))
        old = guard.check_package("npm", "lodahs", registry({"lodahs": npm_doc("lodahs", 3000)}))
        self.assertEqual((young["verdict"], old["verdict"]), ("SKIP", "MAYBE"))
        self.assertEqual(old["lookalike"]["of"], "lodash")

    def test_new_package_is_maybe(self):
        r = guard.check_package("pypi", "brand-new-thing", registry({"brand-new-thing": pypi_doc("brand-new-thing", 3)}))
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertIn("3 day(s) ago", " ".join(r["reasons"]))

    def test_install_time_code_is_maybe(self):
        npm = guard.check_package("npm", "native-thing", registry(
            {"native-thing": npm_doc("native-thing", scripts={"postinstall": "node x.js"})}))
        sdist = guard.check_package("pypi", "old-style", registry({"old-style": pypi_doc("old-style", wheel=False)}))
        self.assertEqual((npm["verdict"], sdist["verdict"]), ("MAYBE", "MAYBE"))
        self.assertIn("postinstall", " ".join(npm["reasons"]))

    def test_unpublished_npm_name_counts_as_missing(self):
        r = guard.check_package("npm", "gone", registry({"gone": npm_doc("gone", versions=False)}))
        self.assertEqual((r["verdict"], r["exists"]), ("SKIP", False))

    def test_bad_name_and_bad_registry(self):
        self.assertEqual(guard.check_package("pypi", "a; rm -rf /", registry({}))["verdict"], "SKIP")
        self.assertFalse(guard.check_package("cargo", "serde", registry({}))["checked"])


class ReleaseAge(unittest.TestCase):
    """The latest release, not the package: hijacked accounts publish poisoned releases of real ones."""

    def check(self, eco, doc):
        return guard.check_package(eco, doc["name"] if eco == "npm" else doc["info"]["name"],
                                   registry({doc["name"] if eco == "npm" else doc["info"]["name"]: doc}))

    def test_settled_latest_release_is_go_and_says_when(self):
        r = self.check("npm", npm_history("settled", [("1.0.0", 900, None, "ann"), ("1.1.0", 30, None, "ann")]))
        self.assertEqual(r["verdict"], "GO")
        self.assertEqual((r["previous_version"], r["latest_age_days"]), ("1.0.0", 30))
        self.assertIn("latest version 1.1.0 published", r["reasons"][-1])

    def test_days_old_release_is_maybe_and_names_the_version_to_pin(self):
        r = self.check("pypi", pypi_history("fresh", [("2.0", 900, True), ("2.1", 2, True)]))
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertEqual(r["latest_age_days"], 2)
        self.assertIn("pin 2.0 until this one is 7 days old", " ".join(r["reasons"]))

    def test_days_old_release_adding_an_install_script_is_skip(self):
        r = self.check("npm", npm_history("wormed", [("4.0.0", 900, None, "ann"),
                                                     ("4.0.1", 0, {"preinstall": "node setup.mjs"}, "ann")]))
        self.assertEqual(r["verdict"], "SKIP")
        self.assertEqual(r["new_install_code"], ["preinstall"])
        self.assertIn("Install 4.0.0 instead", " ".join(r["reasons"]))

    def test_old_release_that_added_an_install_script_is_maybe(self):
        r = self.check("npm", npm_history("hooked", [("1.0.0", 900, None, "ann"),
                                                     ("1.1.0", 60, {"postinstall": "x"}, "ann")]))
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertIn("adds install-time code that 1.0.0 did not run: postinstall", " ".join(r["reasons"]))

    def test_script_already_present_before_is_not_new(self):
        r = self.check("npm", npm_history("steady", [("1.0.0", 900, {"postinstall": "x"}, "ann"),
                                                     ("1.1.0", 60, {"postinstall": "x"}, "ann")]))
        self.assertEqual(r["new_install_code"], [])

    def test_new_publishing_account_is_maybe(self):
        r = self.check("npm", npm_history("handover", [("1.0.0", 900, None, "ann"), ("1.1.0", 60, None, "bob")]))
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertEqual(r["publisher_change"], {"from": "ann", "to": "bob"})

    def test_pypi_release_that_dropped_its_wheel_is_new_install_code(self):
        r = self.check("pypi", pypi_history("nowheel", [("1.0", 900, True), ("1.1", 60, False)]))
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertTrue(r["new_install_code"][0].startswith("build script"))
        self.assertIsNone(r["publisher_change"])

    def test_yanked_release_is_not_the_previous_one(self):
        doc = pypi_history("yank", [("1.0", 900, True), ("1.1", 400, True), ("1.2", 60, True)])
        for f in doc["releases"]["1.1"]:
            f["yanked"] = True
        self.assertEqual(self.check("pypi", doc)["previous_version"], "1.0")

    def test_missing_release_date_is_not_checked_never_go(self):
        doc = npm_history("nodate", [("1.0.0", 900, None, "ann")])
        del doc["time"]["1.0.0"]
        r = self.check("npm", doc)
        self.assertEqual(r["verdict"], "MAYBE")
        self.assertIn("release age is not checked", " ".join(r["reasons"]))

    def test_first_release_has_no_previous_and_says_wait(self):
        r = self.check("npm", npm_history("solo", [("1.0.0", 40, None, "ann")]))
        self.assertIsNone(r["previous_version"])
        r = self.check("npm", npm_history("solo2", [("0.1.0", 400, None, "ann"), ("1.0.0", 1, None, "ann")]))
        self.assertIn("pin 0.1.0", " ".join(r["reasons"]))


class Lookalikes(unittest.TestCase):
    def test_table(self):
        cases = [("pypi", "requests", None), ("pypi", "reqeusts", "requests"), ("pypi", "request", "requests"),
                 ("pypi", "python-requests", "requests"), ("npm", "lo-dash", "lodash"),
                 ("npm", "expresss", "express"), ("npm", "expressjs", "express"),
                 ("pypi", "typing_extensions", None),   # PEP 503: the same package
                 ("npm", "ms", None), ("npm", "mz", None),   # short names collide by accident
                 ("pypi", "totally-unrelated-name", None)]
        for eco, name, want in cases:
            with self.subTest(name=name):
                got = guard.lookalike(eco, name)
                self.assertEqual(got["of"] if got else None, want)

    def test_no_popular_name_is_a_lookalike_of_another(self):
        for eco, names in guard.POPULAR.items():
            for name in names:
                self.assertIsNone(guard.lookalike(eco, name), "%s:%s" % (eco, name))


class Parsing(unittest.TestCase):
    def test_install_lines_and_flags(self):
        cases = [(["pip", "install", "requests==2.31", "flask>=2"], [("pypi", "requests"), ("pypi", "flask")]),
                 (["pip install -U requests[socks]"], [("pypi", "requests")]),
                 (["npm", "i", "--save-dev", "@types/node@20", "left-pad"], [("npm", "@types/node"), ("npm", "left-pad")]),
                 (["uv", "add", "httpx"], [("pypi", "httpx")]),
                 (["--npm", "react"], [("npm", "react")]),
                 (["pypi:requests", "npm:react"], [("pypi", "requests"), ("npm", "react")]),
                 (["fastapi"], [(None, "fastapi")])]
        for argv, want in cases:
            with self.subTest(argv=argv):
                self.assertEqual(guard.parse_targets(argv), want)


class Cli(unittest.TestCase):
    def run_guard(self, argv, fetch):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = guard.main(argv, fetch)
        return code, out.getvalue()

    def test_exit_codes_follow_the_worst_verdict(self):
        fetch = registry({"requests": pypi_doc("requests"), "newish": pypi_doc("newish", 2)})
        self.assertEqual(self.run_guard(["--pypi", "requests"], fetch)[0], 0)
        self.assertEqual(self.run_guard(["--pypi", "requests", "newish"], fetch)[0], 1)
        self.assertEqual(self.run_guard(["--pypi", "requests", "nope"], fetch)[0], 2)
        self.assertEqual(self.run_guard([], fetch)[0], 2)

    def test_no_registry_named_reports_where_it_exists(self):
        code, out = self.run_guard(["requests"], registry({"requests": pypi_doc("requests")}))
        self.assertEqual(code, 0)
        self.assertIn("pypi:requests", out)
        self.assertNotIn("npm:requests", out)

    def test_mcp_tool_validates_input(self):
        import repohunter_mcp as mcp
        self.assertIn("check_package", mcp.SKILLS)
        self.assertIn("error", mcp.skill_check_package({"name": "x", "ecosystem": "cargo"}))


class Doctor(unittest.TestCase):
    def rows(self, env, tools, probe):
        return {name: ok for ok, name, _detail, _fix in rh.doctor_checks(
            env=env, which=lambda t: "/usr/bin/" + t if t in tools else None, probe=probe)}

    def test_ready_machine(self):
        got = self.rows({"GITHUB_TOKEN": "x"}, {"git", "node"}, lambda: (4999, 5000))
        self.assertEqual((got["git"], got["GitHub token"], got["GitHub reachable"], got["yt-dlp"]),
                         (True, True, True, None))

    def test_missing_token_is_optional_but_no_git_and_no_network_fail(self):
        def down():
            raise OSError("offline")
        got = self.rows({}, set(), down)
        self.assertEqual((got["git"], got["GitHub token"], got["GitHub reachable"]), (False, None, False))

    def test_used_up_rate_limit_fails(self):
        self.assertFalse(self.rows({}, {"git"}, lambda: (0, 60))["GitHub reachable"])

    def test_token_value_is_never_printed(self):
        for _ok, _name, detail, fix in rh.doctor_checks(env={"GITHUB_TOKEN": "s3cr3t-value"},
                                                        which=lambda t: None, probe=lambda: (1, 60)):
            self.assertNotIn("s3cr3t-value", detail + fix)


if __name__ == "__main__":
    unittest.main()
