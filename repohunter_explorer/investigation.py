"""RepoHunter v0.9.0: coordinate independent reviewers over a fixed, untrusted evidence set."""
import copy
import http.client
import json
import re
from .decisions import annotate
from concurrent.futures import ThreadPoolExecutor, wait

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


def coordinate(evidence, reviewers, max_workers=4, timeout=None):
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
    try:
        futs = {n: pool.submit(reviewers[n], copy.deepcopy(clean)) for n in names}
        done, _ = wait(list(futs.values()), timeout=timeout)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for n in names:
        fut = futs[n]
        if fut not in done or fut.cancelled():
            errors.append({"reviewer": n, "error": "timeout"})
            continue
        exc = fut.exception()
        if exc is not None:
            errors.append({"reviewer": n, "error": "raised " + type(exc).__name__})
            continue
        try:
            parsed, reason = _parse(n, fut.result(), ids)
        except Exception:  # pathological objects in an untrusted response
            parsed, reason = None, "response could not be validated"
        if reason is not None:
            errors.append({"reviewer": n, "error": "rejected: " + reason})
        else:
            findings.extend(parsed)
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


def _local_review(model, rows):
    """Loopback only. No repository prose, paths, source or credentials in model input."""
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}", model) or "cloud" in model.lower():
        raise ValueError("Choose an installed local model")
    if not rows:
        return []
    facts = [{k: r[k] for k in ("id", "importers", "test_importers")} for r in rows]
    questions = {
        "integration": "Which integration test exercises the interaction between this module and its callers?",
        "compatibility": "How would you check that existing callers still work after an interface change?",
        "rollback": "If a caller fails after deployment, how would you roll back this change?",
    }
    schema = {"type": "object", "properties": {
        "citation": {"type": "string", "enum": [r["id"] for r in rows]},
        "topic": {"type": "string", "enum": list(questions)}},
        "required": ["citation", "topic"], "additionalProperties": False}
    body = {"model": model, "stream": False, "format": schema,
            "options": {"temperature": 0, "num_predict": 100},
            "prompt": "Prioritize one module and a handover topic from its static import counts. "
                      "Favor many callers and few direct test importers. The citation must be one supplied ID. "
                      "Choose integration, compatibility or rollback. " + json.dumps(facts)}
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=45)
    try:
        conn.request("POST", "/api/generate", json.dumps(body), {"Content-Type": "application/json"})
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("Local model unavailable")
        data = json.loads(reply.read(65536))
        if data.get("done") is not True:
            raise ValueError("Incomplete local model response")
        item = json.loads(data["response"])
        if set(item) != {"citation", "topic"}:
            raise ValueError("Invalid choice")
        return [{"evidence_ids": [item["citation"]], "summary": questions[item["topic"]]}]
    finally:
        conn.close()


def investigate(graph, model=None):
    rows = _evidence(graph)
    reviewers = {"Architecture": _architecture, "Test evidence": _tests}
    if model:
        reviewers["Local model"] = lambda items: _local_review(model, items)
    report = coordinate(rows, reviewers, timeout=50)
    report.update(evidence=rows, digest=graph["snapshot"]["digest"], reviewers=sorted(reviewers))
    return report


def investigation_mode(argv):
    import argparse
    import subprocess
    from pathlib import Path
    from . import build_map, RepoCommandConfig
    from .report import report_html

    parser = argparse.ArgumentParser(prog="repohunter investigate")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--model", help="Optional local Ollama model for an additional handover question")
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != ".html" or args.output.exists():
        parser.error("Choose a new .html file.")
    try:
        graph = build_map(args.repo)
        review = graph["investigation"] = investigate(graph, args.model)
        html = report_html(graph)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(html)
    except (OSError, ValueError, RepoCommandConfig, subprocess.SubprocessError):
        parser.error("Could not write review. Check the checkout and output path.")
    print("Review %s locally. Check paths and evidence before sharing." % args.output)
    if not review["complete"]:
        print("Incomplete review. Check the reviewer status in the report.")
        return 1
    return 0
