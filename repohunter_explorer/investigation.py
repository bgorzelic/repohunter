"""RepoHunter v0.10.0: coordinate independent reviewers over a fixed, untrusted evidence set."""
import copy
from .choice import choose, QUESTIONS, PROVIDERS
import json
from collections import defaultdict
from .decisions import annotate
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as ReviewTimeout

FIELDS = (("id", str), ("file", str), ("kind", str), ("severity", str), ("line", int),
          ("importers", int), ("test_importers", int))
MAX_SUMMARY = 2000


def _check_evidence(evidence):
    if type(evidence) is not list:
        raise TypeError("evidence must be a list")
    ids, clean = set(), []
    for i, item in enumerate(evidence):
        if type(item) is not dict:
            raise TypeError("evidence[%d] must be a dict" % i)
        for key, typ in FIELDS:
            if key not in item or type(item[key]) is not typ:
                raise TypeError("evidence[%d].%s must be %s" % (i, key, typ.__name__))
        if not item["id"] or item["id"] in ids:
            raise ValueError("evidence[%d].id is empty or duplicate" % i)
        if item["line"] < 0:
            raise ValueError("evidence[%d].line must be non-negative" % i)
        if not 0 <= item["test_importers"] <= item["importers"]:
            raise ValueError("Invalid import counts")
        ids.add(item["id"])
        clean.append({key: item[key] for key, _ in FIELDS})
    return ids, clean


def _parse(name, resp, ids):
    if type(resp) is not list:
        return None, "response is not a list"
    out = []
    for i, f in enumerate(resp):
        if type(f) is not dict or set(f) != {"evidence_ids", "summary"}:
            return None, "item %d malformed" % i
        cites, summary = f["evidence_ids"], f["summary"]
        if type(cites) is not list or not cites or any(type(c) is not str for c in cites):
            return None, "item %d evidence_ids malformed" % i
        if len(set(cites)) != len(cites):
            return None, "item %d has duplicate citations" % i
        if not set(cites) <= ids:
            return None, "item %d cites unknown evidence" % i
        if type(summary) is not str or not summary.strip() or len(summary) > MAX_SUMMARY:
            return None, "item %d summary malformed" % i
        out.append({"reviewer": name, "evidence_ids": list(cites), "summary": summary})
    return out, None


def coordinate(evidence, reviewers, max_workers=4, timeout=None, notify=None):
    """Run each reviewer on a fresh copy of evidence; return a JSON-ready result dict."""
    ids, clean = _check_evidence(evidence)
    if type(reviewers) is not dict or not all(
        type(k) is str and k and callable(v) for k, v in reviewers.items()
    ):
        raise TypeError("reviewers must map non-empty str names to callables")
    if type(max_workers) is not int or not 1 <= max_workers <= 8:
        raise ValueError("max_workers must be between 1 and 8")
    names = sorted(reviewers)
    findings, errors = [], []
    if not names:
        raise ValueError("At least one reviewer is required")
    pool = ThreadPoolExecutor(max_workers=min(max_workers, len(names)))
    def run(name):
        if notify:
            notify(name, "running")
        return reviewers[name](copy.deepcopy(clean))

    pending = {pool.submit(run, name): name for name in names}
    try:
        for future in as_completed(list(pending), timeout=timeout):
            name = pending.pop(future)
            try:
                parsed, reason = _parse(name, future.result(), ids)
            except Exception as exc:
                reason = "raised " + type(exc).__name__
            if reason:
                errors.append({"reviewer": name, "error": reason})
            else:
                findings.extend(parsed)
            if notify:
                notify(name, "failed" if reason else "complete")
    except ReviewTimeout:
        for name in pending.values():
            errors.append({"reviewer": name, "error": "timeout"})
            if notify:
                notify(name, "failed")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    findings.sort(key=lambda item: item["reviewer"])
    errors.sort(key=lambda item: item["reviewer"])
    return {"findings": findings, "errors": errors, "complete": not errors}


def _evidence(graph):
    """Rank by distinct direct importing files. Only map-derived counts feed reviewers."""
    nodes = [dict(n) for n in graph["nodes"]]
    annotate({"nodes": nodes, "edges": graph["edges"]})
    # Tie-break by UTF-16 code units to match the browser even for non-BMP paths.
    selected = [n for n in nodes if n["decisions"]["importers"]]
    selected.sort(key=lambda n: (-len(n["decisions"]["importers"]), n["id"].encode("utf-16-be", "surrogatepass")))
    result = []
    for node in selected[:8]:
        counts = node["decisions"]
        sources, tests = len(counts["importers"]), len(counts["direct_tests"])
        result.append({"id": "E%d" % (1 + len(result)), "file": node["id"], "line": 0,
                       "kind": "Direct importers %d · Direct test importers %d" % (sources, tests),
                       "severity": "review", "importers": sources, "test_importers": tests})
    return result


def _architecture(rows):
    return [{"evidence_ids": [r["id"]],
             "summary": "Check callers before changing the interface. " + r["kind"] + "."}
            for r in rows[:3]]


def _tests(rows):
    return [{"evidence_ids": [r["id"]],
             "summary": "Ask which integration tests exercise this file. The map shows no direct test import."}
            for r in rows if not r["test_importers"]][:3]


def scan_inputs(inputs):
    """Group only literal examples. Discard command text, URLs and excerpts."""
    from repohunter import scan_text, _installer_key
    groups = {}
    count = 0
    for path, text in inputs:
        count += 1
        for hit in scan_text(path, text):
            kind = hit["kind"]
            example = _installer_key(path, text) if kind.startswith("piped shell") else None
            context = "Documented example" if example else (
                "Documentation" if path.lower().endswith(".md") else "Script or configuration")
            key = (kind, example or path)
            groups.setdefault(key, {"files": [], "context": context, "kind": kind,
                                    "severity": hit["severity"]})["files"].append(path)
    return {"checked": count, "groups": list(groups.values())}


def provenance(graph):
    from . import SOURCE_EXTENSIONS
    from pathlib import Path
    marks, matches = [], defaultdict(list)
    for n in graph["nodes"]:
        d = n.get("declarations") or {}
        if d.get("tools") or d.get("models") or (n.get("authorship") or {}).get("ai"):
            marks.append(n["id"])
        if n.get("sha256") and n.get("bytes") and Path(n["id"]).suffix in SOURCE_EXTENSIONS:
            matches[n["sha256"]].append(n["id"])
    scope = graph.get("scope", {})
    licenses = scope.get("licensing", {}).get("signals", [])
    return {"markers": marks, "matches": [v for v in matches.values() if len(v) > 1],
            "licenses": licenses, "shallow": scope.get("authorship", {}).get("shallow")}


def challenge(graph, rows, findings):
    """Recompute references. Only exact supported claims or fixed questions may survive."""
    expected = _evidence(graph)
    if rows != expected:
        raise ValueError("Counts disagree with snapshot")
    by_id = {r["id"]: r for r in expected}
    for f in findings:
        cite, = f["evidence_ids"]
        row = by_id[cite]
        if f["reviewer"] == "Architecture":
            valid = f["summary"] == ("Check callers before changing the interface. Direct importers %d · "
                                     "Direct test importers %d." % (row["importers"], row["test_importers"]))
        elif f["reviewer"] == "Test evidence":
            valid = (not row["test_importers"] and f["summary"] ==
                     "Ask which integration tests exercise this file. The map shows no direct test import.")
        else:
            valid = f["reviewer"] in PROVIDERS.values() and f["summary"] in QUESTIONS.values()
        if not valid:
            raise ValueError("Unsupported conclusion")
    return {"checked": len(findings), "excluded": len(graph.get("excluded", [])),
            "unresolved": len(graph.get("unresolved_imports", []))}


def investigate(graph, model=None, *, provider="ollama", allow_remote=False, inputs=(), skipped=0, publish=None):
    from threading import Lock
    events, details, lock = [], {}, Lock()
    rows = _evidence(graph)

    def notify(name, state):
        if name == "Security" and skipped and state == "complete":
            state = "incomplete"
        with lock:
            events.append({"reviewer": name, "state": state})
            if publish:
                publish({"events": events, "digest": graph["snapshot"]["digest"]})

    def collect(name, fn):
        def run(items):
            details[name] = fn()
            return []
        return run

    reviewers = {"Architecture": _architecture, "Test evidence": _tests,
                 "Security": collect("security", lambda: scan_inputs(inputs)),
                 "Provenance": collect("provenance", lambda: provenance(graph))}
    if model:
        reviewers[PROVIDERS[provider]] = lambda items: choose(provider, model, items, allow_remote)
    report = coordinate(rows, reviewers, timeout=50, notify=notify)
    notify("Challenge", "running")
    try:
        report["challenge"] = challenge(graph, rows, report["findings"])
    except (ValueError, KeyError, TypeError):
        report["findings"] = []
        report["complete"] = False
        report["errors"].append({"reviewer": "Challenge", "error": "Unsupported claim"})
    notify("Challenge", "complete" if "challenge" in report else "failed")
    failed = {e["reviewer"].lower() for e in report["errors"]}
    report.update({k: v for k, v in details.copy().items() if k not in failed})
    if skipped:
        report["complete"] = False
        report["errors"].append({"reviewer": "Security", "error": "%d files skipped at input limit" % skipped})
    report.update(evidence=rows, digest=graph["snapshot"]["digest"], events=events,
                  reviewers=sorted(reviewers) + ["Challenge"])
    return report


class ReviewInputs:
    """Keep only eligible, already decoded map files within a fixed budget."""
    def __init__(self):
        self.files = []
        self.remaining = 8_000_000
        self.skipped = 0

    def __call__(self, path, text):
        from repohunter import _is_agent_config, _interesting_top_file
        if not (_is_agent_config(path) or ("/" not in path and _interesting_top_file(path))):
            return
        size = len(text.encode())
        if size > self.remaining:
            self.skipped += 1
            return
        self.files.append((path, text))
        self.remaining -= size


def investigation_mode(argv):
    import argparse
    import subprocess
    import threading
    import webbrowser
    from pathlib import Path
    from . import build_map, make_server, RepoCommandConfig
    from .report import report_html

    parser = argparse.ArgumentParser(prog="repohunter investigate")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--model", help="Optional model ID. Defaults to local Ollama when supplied alone.")
    parser.add_argument("--provider", choices=list(PROVIDERS), default="ollama")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Send anonymous IDs and import counts to the selected provider. Charges may apply.")
    parser.add_argument("--live", action="store_true", help="Show reviewer progress on a loopback map until Ctrl-C")
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser in live mode")
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.provider != "ollama" and not (args.model and args.allow_remote):
        parser.error("Remote review requires --model and --allow-remote.")
    if args.output.suffix.lower() != ".html" or args.output.exists():
        parser.error("Choose a new .html file.")
    server = None
    inputs = ReviewInputs()
    try:
        graph = build_map(args.repo, review_inputs=inputs)
        ready = threading.Event()
        payload = b'{"events":[]}'

        def activity():
            ready.set()
            return payload

        def publish(data):
            nonlocal payload
            payload = json.dumps(data).encode()

        if args.live:
            server = make_server(dict(graph, live_review=True), activity=activity)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = "http://127.0.0.1:%d/" % server.server_port
            print(url, flush=True)
            if not args.no_open:
                webbrowser.open(url)
            ready.wait(8)
        review = graph["investigation"] = investigate(
            graph, args.model, inputs=inputs.files, skipped=inputs.skipped, provider=args.provider,
            allow_remote=args.allow_remote, publish=publish if server else None)
        html = report_html(graph)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(html)
        print("Review %s locally. Check paths and evidence before sharing." % args.output, flush=True)
        if server:
            publish(dict(review, finished=True))
            print("Live review finished. Press Ctrl-C to stop the viewer.", flush=True)
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                pass
    except (OSError, ValueError, RepoCommandConfig, subprocess.SubprocessError):
        parser.error("Could not write review. Check the checkout and output path.")
    finally:
        if server:
            server.shutdown()
            server.server_close()
    if not review["complete"]:
        print("Incomplete review. Check the reviewer status in the report.")
        return 1
    return 0
