# RepoHunter Explorer (`repohunter_explorer`)

Local, read-only 3-D repository anatomy explorer. Inspects Git-tracked text files, Python AST declarations,
and optional TypeScript/JavaScript AST declarations without executing analyzed code or serving source
file bodies to the browser. See [current user guide](../docs/explorer.md) for compiler configuration.

## December 6 update

The implementation now includes TS/TSX/JS/JSX/MJS/CJS/MTS/CTS files, with optional local compiler AST
analysis (`REPOHUNTER_TYPESCRIPT` or an installed working `tsc`). Missing parser support falls back to
structure-only nodes with a visible warning. Relative import resolution is conservative; aliases,
external packages and dynamic imports remain unresolved. `scope` and `unresolved_imports` are additive
manifest fields. Tests directories and `.test.`/`.spec.` filenames classify as Tests; TSX/JSX and static
assets classify as Interface. Districts are sized from actual counts; Flat map is true axis-aligned
orthographic and ignores orbit. The older detailed baseline below describes the original Python-only
implementation; the linked user guide and source are authoritative for these updated behaviors.

## Architecture Overview

```
repohunter_explorer/
├── __init__.py          # CLI, Git/AST mapper (build_map), static exporter (export_map), HTTP server (make_server)
├── __main__.py          # Module entrypoint (`python -m repohunter_explorer`)
└── static/
    ├── index.html       # Semantic UI shell, toolbar, canvas viewport, inspector, accessible file list
    ├── app.js           # 3-D perspective projection, painter's-order hit-testing, inspector, walkthrough
    └── style.css        # Dark-mode layout, responsive breakpoints, focus/accessibility styles
```

### Execution Modes (`main`)

Run via `python -m repohunter_explorer` (or `repohunter_explorer.main()`):

| Flag | Default | Behavior |
| :--- | :--- | :--- |
| `--repo <path>` | `Path.cwd()` | Target Git checkout root to map |
| `--port <int>` | `8768` | Loopback port on `127.0.0.1` |
| `--json` | `False` | Print the `repohunter.map.v1` JSON manifest to stdout and exit |
| `--export <dir>` | `None` | Write an offline-hostable static bundle to `<dir>` (fails if `<dir>` exists) |

---

## Backend (`__init__.py`)

### 1. Snapshot & File Discovery (`build_map(root)`)

1. **Git baseline:** Runs `git -C <root> rev-parse HEAD`, `git ls-files -z`, and `git diff HEAD --name-only -z`.
2. **Candidate set:** Unions tracked files with any existing paths from `FEATURE_FILES` (`repohunter_explorer/*`, `test_explorer.py`, `docs/explorer.md`), capped at `MAX_FILES = 2000`.
3. **Exclusion filters** (recorded in `excluded` with reason):
   - `outside-public-text-scope`: Any path component in `PRIVATE` (`data`, `.cache`, `.git`, `.claude`, `.agents`, `node_modules`, `build`, `dist`), filename containing `secret`, `credential`, `.env`, `.key`, `config.json`, or `lock`, or extension/name outside `EXTENSIONS` (`.py`, `.js`, `.html`, `.css`, `.md`, `.toml`, `.yml`, `.yaml`, `.sh`) and `SPECIAL` (`LICENSE`, `Dockerfile`, `MANIFEST.in`).
   - `symlink`: Any symlink along the path from `root` to `target`.
   - `missing-or-outside-root`: Non-files or resolved paths escaping `root`.
   - `size-limit`: Files larger than `MAX_BYTES = 512_000`.
   - `unreadable-text`: `OSError` or non-UTF-8 content.
4. **Role classification (`_role(path)`):**
   - `tests`: filename starts with `test_`
   - `interface`: top-level dir in `('site', 'brand-assets')` or suffix in `('.html', '.css')`
   - `tools`: top-level dir in `('scripts', 'examples', 'worker')`
   - `docs`: suffix `.md` or filename `LICENSE`
   - `engine`: suffix `.py`
   - `config`: fallback for remaining allowlisted files (e.g. `.toml`, `.yml`, `.sh`, `Dockerfile`)
5. **Python AST analysis:**
   - Parses `.py` files with `ast.parse(text)` (never executes code).
   - Extracts top-level `FunctionDef`, `AsyncFunctionDef`, `ClassDef`, and class methods (`ClassName.method_name`) with line numbers.
   - Resolves `ast.Import` and `ast.ImportFrom` (including relative imports) against internal repo modules (`modules` map) to emit `edges`; unresolved top-level module names are collected into `external_modules`.
   - Syntax/recursion errors set `analysis = 'parse-error'` without leaking exception text.

### 2. Evidence Schema (`repohunter.map.v1`)

```json
{
  "schema": "repohunter.map.v1",
  "repository": "<root.name>",
  "snapshot": {
    "head": "<40-char-sha>",
    "digest": "<sha256 of sorted nodes, sorted edges, analyzer and compiler version>",
    "digest_version": 2,
    "analyzer": "<sha256 of the explorer's own parser sources>",
    "state": "clean | modified",
    "observed_at": "<ISO-8601 UTC>"
  },
  "nodes": [
    {
      "id": "relative/path.py",
      "name": "path.py",
      "role": "engine | tests | interface | docs | tools | config",
      "lines": 123,
      "bytes": 4567,
      "sha256": "<hex>",
      "symbols": [{"name": "fn", "kind": "function | async? | class | method", "line": 10}],
      "modified": false,
      "analysis": "python-ast | structure-only | parse-error"
    }
  ],
  "edges": [
    {"source": "a.py", "target": "b.py", "line": 3, "kind": "import", "evidence": "python-ast"}
  ],
  "excluded": [{"path": "...", "reason": "..."}],
  "external_modules": ["json", "pathlib"],
  "limits": ["..."]
}
```

### 3. HTTP Server (`make_server`) & Static Export (`export_map`)

- **Loopback-only:** `ThreadingHTTPServer(('127.0.0.1', port), Handler)`.
- **Host allowlist:** Rejects requests whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` with `403` (prevents DNS rebinding).
- **Read-only routes:** Only `GET` and `HEAD` for `/`, `/app.js`, `/style.css`, `/api/map.json`, and legacy `/api/map` (`404` otherwise; `405` for `POST`/`PUT`/`DELETE`/`PATCH`).
- **Security headers:**
  - `Content-Security-Policy: default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`
  - `X-Content-Type-Options: nosniff`
  - `Referrer-Policy: no-referrer`
  - `Cache-Control: no-store`
- **Static export (`export_map`):** Creates a new directory (`exist_ok=False`), copies `index.html`, `app.js`, `style.css`, writes `api/map.json` plus legacy `api/map`, and generates `_headers` with CSP rules. Relative asset/JSON URLs support subdirectory hosting; the `.json` route supplies MIME compatibility without `_headers`.

---

## Frontend (`static/`)

- **`index.html`:** Accessible structure with skip link (`#files`), role filter, live search, `3-D map` / `Flat map` toggle, `Walk through RepoHunter` tour, `Export evidence` JSON download, `#map` canvas, `#detail` inspector, `#file-list` fallback, and `What this map can prove` methodology panel.
- **`app.js`:**
  - **Layout:** Arranges the 6 roles into a 3×2 grid of plates (`centers`), packing each role's files into a square sub-grid. Building height scales with `min(170, 10 + sqrt(lines) * 4.3)`.
  - **Projection & Hit-Testing:** Custom 3-D yaw/pitch perspective projection (`project(x, y, z)`). Buildings are depth-sorted back-to-front; pointer clicks test `projected` in reverse order using point-in-polygon (`contains`).
  - **Interactions:** Pointer drag to orbit, wheel or `+`/`-` buttons to zoom, keyboard arrows/`+`/`-`/`Home` on the focused canvas, and click-to-inspect with bidirectional import navigation.
- **`style.css`:** Dark theme (`#070b16` background, `#38bdf8` cyan, `#b8ff3c` lime focus/active state), responsive grid collapsing to single-column under `1000px`/`700px`, and `prefers-reduced-motion` support.

## Find projects in a local workspace

```sh
python3 -m repohunter_explorer.inventory --root ~/dev/projects --include 'my-*'
python3 -m repohunter_explorer.inventory --root ~/dev/projects --exclude 'company-*' --format html > /tmp/repohunter-workspace.html
```

Packaged installs can use `repohunter-inventory` with the same flags.
The inventory looks one folder deep, skips symlinks, and does not read manifests,
Git remotes, or source. Use an explicit allowlist when the workspace mixes
personal and company projects. Build markers are hints, not proof of a runnable
app, a deployment, or an open-source license. Open the HTML locally in a browser.
