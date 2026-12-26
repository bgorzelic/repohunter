#!/usr/bin/env python3
"""RepoHunter package guard: check a package NAME before anything installs it.

AI coding agents sometimes invent package names, and attackers register the names they invent, or
names one keystroke away from a popular package. This reads the registry itself (PyPI or npm) and
answers these questions, each from a fact you can check by hand:

  1. Does the package exist?
  2. Is its name a near-copy of a much better known package?
  3. Was it first published only days ago?
  4. Does installing it run code (npm install scripts, or a PyPI release with no wheel)?
  5. Is its latest release only days old? Hijacked maintainer accounts publish poisoned releases
     of real packages; a short wait lets registries and scanners catch them.
  6. Does the latest release add install-time code the previous release did not run, or (npm)
     come from a different publishing account?

It never installs or downloads the package. A failed lookup is "not checked", never "clean".
Stdlib only.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "RepoHunter-guard/0.1"
PYPI = "https://pypi.org/pypi/%s/json"
NPM = "https://registry.npmjs.org/%s"
LIMIT = 64000000            # bytes; npm's full document for a long-lived package passes 30 MB
NEW_DAYS = 30               # first published this recently is worth a second look
LOOKALIKE_NEW_DAYS = 365    # a near-copy of a popular name that is also this young is a SKIP
MIN_LOOKALIKE_LEN = 5       # shorter names collide by accident too often to mean anything
RELEASE_COOLDOWN_DAYS = 7   # a latest release younger than this is worth waiting out

# Well-known names per registry. Used only as the "much better known package" side of the
# lookalike check, so a missing entry costs a missed warning, never a false one.
POPULAR = {
    "pypi": (
        "requests urllib3 setuptools certifi idna charset-normalizer python-dateutil typing-extensions "
        "packaging numpy six pyyaml botocore boto3 s3transfer pip cryptography wheel jmespath attrs "
        "protobuf markupsafe jinja2 click importlib-metadata zipp platformdirs pandas pytz filelock "
        "virtualenv pydantic pyjwt cffi pycparser colorama pluggy pytest tomli fsspec awscli psutil "
        "rsa pyasn1 sqlalchemy wrapt google-api-core googleapis-common-protos pyparsing aiohttp yarl "
        "multidict frozenlist scipy pillow greenlet decorator grpcio oauthlib tzdata pygments "
        "requests-oauthlib exceptiongroup iniconfig openpyxl werkzeug flask soupsieve beautifulsoup4 "
        "anyio sniffio h11 httpcore httpx tqdm rich lxml pyarrow matplotlib scikit-learn isodate "
        "docutils markdown-it-py mdurl async-timeout cachetools google-auth pyopenssl more-itertools "
        "tomlkit coverage psycopg2 psycopg2-binary redis pymysql django fastapi starlette uvicorn "
        "gunicorn celery kombu msgpack regex tenacity distlib dill jsonschema referencing rpds-py "
        "sympy networkx tensorflow torch torchvision keras transformers tokenizers huggingface-hub "
        "openai anthropic langchain tiktoken selenium playwright paramiko pynacl bcrypt docker "
        "kubernetes ansible black ruff mypy flake8 isort pylint poetry tox nox ipython jupyter "
        "notebook ipykernel seaborn plotly opencv-python pymongo elasticsearch python-dotenv "
        "pendulum arrow shapely scrapy tornado websockets pyzmq toml xmltodict tabulate termcolor "
        "pexpect ptyprocess prompt-toolkit wcwidth traitlets nltk spacy gensim xgboost lightgbm "
        "streamlit gradio dash alembic mako passlib orjson ujson simplejson marshmallow pydantic-core "
        "annotated-types typer httptools uvloop watchfiles email-validator dnspython sentry-sdk"
    ).split(),
    "npm": (
        "lodash react react-dom express axios chalk commander debug request moment async bluebird "
        "underscore uuid typescript webpack babel-core eslint prettier jest mocha chai tslib rxjs "
        "vue angular jquery next nuxt svelte vite rollup esbuild parcel yargs minimist glob rimraf "
        "mkdirp fs-extra semver inquirer ora dotenv cors body-parser cookie-parser morgan helmet "
        "passport jsonwebtoken bcrypt bcryptjs mongoose sequelize prisma knex redis ioredis mysql "
        "mysql2 sqlite3 socket.io ws node-fetch cross-fetch got superagent cheerio puppeteer "
        "playwright nodemon ts-node concurrently cross-env husky lint-staged colors classnames "
        "prop-types redux react-redux react-router react-router-dom styled-components tailwindcss "
        "postcss autoprefixer sass less core-js regenerator-runtime zod yup joi ajv validator "
        "date-fns dayjs luxon ramda immutable immer nanoid shortid qs query-string form-data multer "
        "sharp jimp handlebars mustache pug marked markdown-it highlight.js three chart.js "
        "electron fastify koa hapi nestjs graphql apollo-server apollo-client openai langchain "
        "aws-sdk firebase stripe twilio nodemailer winston pino bunyan supertest sinon cypress "
        "vitest eslint-plugin-react eslint-config-prettier babel-loader css-loader style-loader "
        "html-webpack-plugin source-map-support through2 readable-stream safe-buffer inherits "
        "ms picocolors kleur strip-ansi ansi-styles supports-color escape-string-regexp string-width "
        "wrap-ansi is-number left-pad object-assign once wrappy graceful-fs chokidar micromatch "
        "braces fast-glob execa shelljs open boxen figlet progress cli-table3 prompts enquirer"
    ).split(),
}
AFFIXES = ("python-", "python", "py-", "py", "node-", "node", "js-", "-js", ".js", "js",
           "-python", "-py", "-node", "-lib", "lib", "-sdk", "-core", "-utils", "-cli")


class NotFound(Exception):
    """The registry answered 404: no such package."""


def fetch_json(url):
    """GET a registry document. Raises NotFound on 404 and any other exception on failure."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read(LIMIT + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise NotFound(url) from None
        raise
    if len(raw) > LIMIT:
        raise ValueError("registry response larger than %d bytes" % LIMIT)
    return json.loads(raw.decode("utf-8", "ignore"))


def canonical(ecosystem, name):
    """The registry's own idea of name identity: PEP 503 on PyPI, lowercase on npm."""
    name = (name or "").strip().lower()
    return re.sub(r"[-_.]+", "-", name) if ecosystem == "pypi" else name


def _squash(name):
    return re.sub(r"[^a-z0-9]", "", name.rsplit("/", 1)[-1].lower())


def _distance_one(a, b):
    """True when a and b differ by one insert, delete, substitute or adjacent swap."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1:]


def lookalike(ecosystem, name):
    """The popular package this name closely imitates, or None. A popular name is never a lookalike."""
    canon = canonical(ecosystem, name)
    known = POPULAR.get(ecosystem, ())
    if canon in {canonical(ecosystem, k) for k in known}:
        return None
    mine = _squash(canon)
    for k in known:
        theirs = _squash(k)
        if len(theirs) < MIN_LOOKALIKE_LEN:
            continue
        if mine == theirs:
            return {"of": k, "how": "same letters, different punctuation"}
        if _distance_one(mine, theirs):
            return {"of": k, "how": "one keystroke apart"}
        for affix in AFFIXES:
            bare = affix.strip("-.")
            if mine in (bare + theirs, theirs + bare):
                return {"of": k, "how": "the popular name with '%s' added" % bare}
    return None


def _days_since(iso):
    try:
        t = time.strptime((iso or "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return max(0, int((time.time() - time.mktime(t) + time.timezone) // 86400))


def _release_facts(latest, previous, new_code, publisher_change, latest_when):
    return {"latest_published": latest_when[:10] if latest_when else None,
            "latest_age_days": _days_since(latest_when) if latest_when else None,
            "previous_version": previous, "new_install_code": new_code,
            "publisher_change": publisher_change}


def _pypi_facts(name, fetch):
    doc = fetch(PYPI % urllib.parse.quote(name, safe=""))
    info = doc.get("info") or {}
    uploads = [f.get("upload_time_iso_8601") or f.get("upload_time")
               for files in (doc.get("releases") or {}).values() for f in (files or [])]
    uploads = sorted(u for u in uploads if u)
    latest = doc.get("urls") or []
    kinds = {f.get("packagetype") for f in latest}
    # Each release: when its first file was uploaded, and whether it has a wheel. Fully yanked
    # releases are skipped: pip will not pick them.
    when = {}
    for version, files in (doc.get("releases") or {}).items():
        live = [f for f in (files or []) if not f.get("yanked")]
        times = sorted(f.get("upload_time_iso_8601") or f.get("upload_time") or "" for f in live)
        times = [t for t in times if t]
        if times:
            when[version] = (times[0], any(f.get("packagetype") == "bdist_wheel" for f in live))
    current = info.get("version")
    latest_when = when.get(current, (None, None))[0]
    earlier = sorted((t, v) for v, (t, _) in when.items() if latest_when and t < latest_when)
    previous = earlier[-1][1] if earlier else None
    new_code = (["build script (the release has no wheel; %s had one)" % previous]
                if previous and latest and "bdist_wheel" not in kinds and when[previous][1] else [])
    facts = {"registry_name": info.get("name") or name, "latest_version": current,
             "first_published": uploads[0][:10] if uploads else None,
             "age_days": _days_since(uploads[0]) if uploads else None,
             "runs_code_on_install": bool(latest) and "bdist_wheel" not in kinds,
             "install_detail": "latest release has no wheel, so installing runs its build script"
             if latest and "bdist_wheel" not in kinds else None,
             "url": "https://pypi.org/project/%s/" % (info.get("name") or name)}
    facts.update(_release_facts(current, previous, new_code, None, latest_when))
    return facts


def _npm_hooks(manifest):
    return [h for h in ("preinstall", "install", "postinstall") if (manifest.get("scripts") or {}).get(h)]


def _npm_facts(name, fetch):
    doc = fetch(NPM % urllib.parse.quote(name, safe="@"))
    versions = doc.get("versions") or {}
    if not versions:
        raise NotFound(name)  # unpublished: the name is listed but nothing can be installed
    latest = (doc.get("dist-tags") or {}).get("latest")
    manifest = versions.get(latest) or {}
    hooks = _npm_hooks(manifest)
    times = doc.get("time") or {}
    created = times.get("created")
    latest_when = times.get(latest)
    earlier = sorted((t, v) for v, t in times.items()
                     if v in versions and v != latest and t and latest_when and t < latest_when)
    previous = earlier[-1][1] if earlier else None
    before = versions.get(previous) or {}
    new_code = [h for h in hooks if h not in _npm_hooks(before)] if previous else []
    who = [((versions.get(v) or {}).get("_npmUser") or {}).get("name") for v in (previous, latest)]
    change = {"from": who[0], "to": who[1]} if previous and all(who) and who[0] != who[1] else None
    facts = {"registry_name": doc.get("name") or name, "latest_version": latest,
             "first_published": created[:10] if created else None,
             "age_days": _days_since(created) if created else None,
             "runs_code_on_install": bool(hooks),
             "install_detail": "runs %s script on install" % ", ".join(hooks) if hooks else None,
             "url": "https://www.npmjs.com/package/%s" % (doc.get("name") or name)}
    facts.update(_release_facts(latest, previous, new_code, change, latest_when))
    return facts


def check_package(ecosystem, name, fetch=fetch_json):
    """One package, one verdict. GO: nothing found. MAYBE: look before you install. SKIP: do not
    install. 'checked' is False when the registry could not be read; that is never a GO."""
    ecosystem = (ecosystem or "").lower()
    out = {"ecosystem": ecosystem, "name": name, "checked": False, "exists": None,
           "verdict": "MAYBE", "reasons": [], "lookalike": None}
    if ecosystem not in ("pypi", "npm"):
        out["reasons"].append("unknown registry '%s': use pypi or npm" % ecosystem)
        return out
    if not re.match(r"^(@[\w.-]+/)?[\w.-]+$", name or ""):
        out.update(verdict="SKIP", reasons=["'%s' is not a valid package name" % name])
        return out
    out["lookalike"] = like = lookalike(ecosystem, name)
    try:
        facts = (_pypi_facts if ecosystem == "pypi" else _npm_facts)(name, fetch)
    except NotFound:
        out.update(checked=True, exists=False, verdict="SKIP")
        out["reasons"].append("No package named '%s' on %s. The name may be invented." % (name, ecosystem))
        if like:
            out["reasons"].append("Did you mean '%s'?" % like["of"])
        return out
    except Exception as e:
        out["reasons"].append("Could not read the registry (%s). Not checked: this is not a clean result."
                              % type(e).__name__)
        return out
    out.update(facts, checked=True, exists=True)
    out["reasons"], out["verdict"] = _judge(facts, like)
    return out


def _judge(facts, like):
    """Reasons and verdict for a package that exists. Shared wording with the worker's port."""
    reasons = []
    age, fresh_age = facts["age_days"], facts["latest_age_days"]
    young = age is not None and age < NEW_DAYS
    fresh = fresh_age is not None and fresh_age < RELEASE_COOLDOWN_DAYS
    latest, previous = facts["latest_version"], facts["previous_version"]
    new_code, change = facts["new_install_code"], facts["publisher_change"]
    if like:
        reasons.append("Name is close to the popular package '%s' (%s)." % (like["of"], like["how"]))
    if young:
        reasons.append("First published %d day(s) ago (%s)." % (age, facts["first_published"]))
    if facts["runs_code_on_install"]:
        reasons.append("Installing it runs code: %s." % facts["install_detail"])
    if fresh and not young:
        reasons.append("Latest version %s was published %d day(s) ago (%s). Hijacked maintainer "
                       "accounts publish poisoned releases of real packages; %s."
                       % (latest, fresh_age, facts["latest_published"],
                          "pin %s until this one is %d days old" % (previous, RELEASE_COOLDOWN_DAYS)
                          if previous else "wait until it is %d days old" % RELEASE_COOLDOWN_DAYS))
    if new_code:
        reasons.append("Version %s adds install-time code that %s did not run: %s."
                       % (latest, previous, ", ".join(new_code)))
    if change:
        reasons.append("Version %s was published by the npm account '%s'; %s was published by '%s'."
                       % (latest, change["to"], previous, change["from"]))
    if age is None:
        reasons.append("The registry gave no first-publish date, so its age is not checked.")
    elif fresh_age is None:
        reasons.append("The registry gave no publish date for version %s, so its release age is not "
                       "checked." % latest)
    if like and age is not None and age < LOOKALIKE_NEW_DAYS:
        reasons.append("A young package with a near-copy name is the typosquat pattern.")
        return reasons, "SKIP"
    if fresh and new_code and previous:
        reasons.append("A days-old release that adds install-time code is how hijacked-account "
                       "releases spread. Install %s instead, or wait." % previous)
        return reasons, "SKIP"
    if like or young or fresh or new_code or change or facts["runs_code_on_install"] \
            or age is None or fresh_age is None:
        return reasons, "MAYBE"
    reasons.append("Exists, first published %s, latest version %s published %s, no near-copy name, "
                   "no install-time code." % (facts["first_published"], latest, facts["latest_published"]))
    return reasons, "GO"


INSTALLERS = {"pip": "pypi", "pip3": "pypi", "uv": "pypi", "pipx": "pypi", "poetry": "pypi",
              "npm": "npm", "pnpm": "npm", "yarn": "npm", "bun": "npm", "npx": "npm"}
VERBS = {"install", "add", "i", "tool", "run", "exec", "dlx"}


def parse_targets(argv):
    """Turn `--npm left-pad`, `pypi:requests` or a pasted `pip install requests==2.0` into
    (ecosystem or None, name) pairs. None means the caller did not say which registry."""
    eco, targets = None, []
    words = [w for a in argv for w in a.split()]
    for i, w in enumerate(words):
        if w in ("--npm", "--pypi"):
            eco = w[2:]
        elif w in INSTALLERS and not targets and i + 1 < len(words) and words[i + 1] in VERBS:
            eco = INSTALLERS[w]
        elif w in VERBS and i and words[i - 1] in INSTALLERS:
            continue
        elif w.startswith("-") or w in ("&&", ";"):
            continue
        else:
            this = eco
            if w.startswith(("pypi:", "npm:")):
                this, w = w.split(":", 1)
            scoped = w.startswith("@")
            w = ("@" if scoped else "") + re.split(r"[=<>!~\[@]", w[1:] if scoped else w, maxsplit=1)[0]
            if w and w != "@":
                targets.append((this, w))
    return targets


def _print(r):
    mark = {"GO": "GO   ", "MAYBE": "MAYBE", "SKIP": "SKIP "}[r["verdict"]]
    print("%s  %s:%s" % (mark, r["ecosystem"], r["name"]))
    for reason in r["reasons"]:
        print("         %s" % reason)
    if r.get("url") and r["verdict"] != "GO":
        print("         %s" % r["url"])


def main(argv=None, fetch=fetch_json):
    """`repohunter guard`. Exit 0 when every name is GO, 1 on any MAYBE, 2 on any SKIP."""
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    targets = parse_targets([a for a in argv if a != "--json"])
    if not targets:
        sys.stderr.write("usage: repohunter guard [--pypi | --npm] <package> [more...]\n"
                         "       repohunter guard pip install requests\n"
                         "       repohunter guard npm install left-pad\n")
        return 2
    results = []
    for eco, name in targets:
        if eco:
            results.append(check_package(eco, name, fetch))
            continue
        # No registry named: check both and report only where the name exists, or both misses.
        both = [check_package(e, name, fetch) for e in ("pypi", "npm")]
        found = [r for r in both if r["exists"] or not r["checked"]]
        results.extend(found or both)
    if as_json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            _print(r)
    verdicts = {r["verdict"] for r in results}
    return 2 if "SKIP" in verdicts else 1 if "MAYBE" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())
