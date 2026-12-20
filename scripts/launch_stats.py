#!/usr/bin/env python3
"""Launch counts from the site's anonymous event log (Workers Analytics Engine).

    CLOUDFLARE_ACCOUNT_ID=... CLOUDFLARE_API_TOKEN=... python3 scripts/launch_stats.py [--days 7]

The token needs "Account Analytics: Read". Counts are estimates: Analytics Engine samples under
load, so every figure is SUM(_sample_interval). The endpoint accepts any request that names the
site as its origin, so treat a sudden spike from one creator code as suspect, not as proof.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DATASET = "repohunter_events"
FUNNEL = ("view", "check", "copy")


def query(sql, account, token):
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/accounts/%s/analytics_engine/sql" % account,
        data=sql.encode(), headers={"Authorization": "Bearer " + token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r).get("data", [])
    except urllib.error.HTTPError as e:
        sys.exit("Cloudflare refused the query (%s): %s" % (e.code, e.read().decode()[:300]))


def table(title, head, rows):
    print("\n" + title)
    if not rows:
        print("  (nothing yet)")
        return
    rows = [[str(c) for c in r] for r in rows]
    widths = [max(len(head[i]), *(len(r[i]) for r in rows)) for i in range(len(head))]
    for r in [list(head)] + rows:
        print("  " + "  ".join(c.ljust(widths[i]) for i, c in enumerate(r)).rstrip())


def funnel(rows):
    """rows: dicts with via, event, n -> one line per creator code, biggest first."""
    by = {}
    for r in rows:
        by.setdefault(r["via"] or "(direct)", {})[r["event"]] = int(float(r["n"]))
    out = []
    for via, ev in sorted(by.items(), key=lambda kv: -kv[1].get("view", 0)):
        views = ev.get("view", 0)
        rate = "%d%%" % round(100 * ev.get("copy", 0) / views) if views else "-"
        out.append([via] + [ev.get(e, 0) for e in FUNNEL] + [rate])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args()
    account, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        sys.exit("Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in the environment.")
    base = ("SELECT %%s, SUM(_sample_interval) AS n FROM %s WHERE timestamp > NOW() - INTERVAL '%d' DAY "
            "GROUP BY %%s ORDER BY n DESC LIMIT 200" % (DATASET, args.days))
    q = lambda cols, group: query(base % (cols, group), account, token)
    print("RepoHunter launch counts, last %d days (estimates)" % args.days)
    table("By creator link", ("via", "views", "checks", "copies", "copy rate"),
          funnel(q("blob3 AS via, blob1 AS event", "via, event")))
    table("Actions", ("event", "detail", "count"),
          [[r["event"], r["detail"] or "-", int(float(r["n"]))]
           for r in q("blob1 AS event, blob4 AS detail", "event, detail")])
    table("Pages viewed", ("page", "views"),
          [[r["page"], int(float(r["n"]))] for r in query(
              "SELECT blob2 AS page, SUM(_sample_interval) AS n FROM %s WHERE blob1 = 'view' AND "
              "timestamp > NOW() - INTERVAL '%d' DAY GROUP BY page ORDER BY n DESC LIMIT 30"
              % (DATASET, args.days), account, token)])


if __name__ == "__main__":
    main()
