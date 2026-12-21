# RepoHunter hosted MCP endpoint

The local `repohunter-mcp` server runs on your machine. Chat products that only reach public HTTPS
servers, ChatGPT among them, cannot use it. This Cloudflare Worker serves the checks that need
nothing but public data, over MCP streamable HTTP:

| Tool | What it answers |
|---|---|
| `check_repo` | GO / MAYBE / SKIP and the score for one public GitHub repository |
| `compare_repos` | The same for two or three, in the order given |
| `check_package` | Does a PyPI or npm name exist, is it a near-copy, is it new, does installing run code |

Read-only, no sign-in, no state. It keeps no per-request log and logs a failed lookup as a status
code only. The map, the scan and everything else that reads source code stay in the local tool.

## Deploy

```bash
cd worker/mcp
npm ci --ignore-scripts
npx wrangler secret put GITHUB_TOKEN
npx wrangler deploy
```

The token needs no scopes: it only raises GitHub's limit for public lookups. Without it the whole
Worker shares 60 lookups an hour.

The Worker answers at `https://mcp.repohunter.dev/mcp`. Check it:

```bash
curl https://mcp.repohunter.dev/health
```

```bash
npx @modelcontextprotocol/inspector@latest
```

In the Inspector choose **Streamable HTTP** and enter the `/mcp` URL.

## List it in ChatGPT

The package to upload is `chatgpt-plugin/` at the repository root.

1. Deploy the Worker (above). The URL cannot be changed after the plugin is published.
2. Verify your developer identity in the OpenAI Platform organization settings.
3. Zip the package: `cd chatgpt-plugin && zip -r ../repohunter-chatgpt.zip .`
4. Upload it at https://platform.openai.com/plugins.
5. The portal shows a domain-verification token. Put it in `wrangler.toml` as
   `OPENAI_APPS_CHALLENGE` under `[vars]`, deploy again, and the Worker serves it at
   `/.well-known/openai-apps-challenge`.
6. Connect the server in the portal, wait for the tool scan, fix anything it reports.
7. Add a demo recording link (required for review), then submit.

`chatgpt-plugin/plugin.json` leaves out what only you can supply: the demo recording, a support
email if you want one shown, and the countries to publish in.

## Change it

- `src/app.js` holds the tools and the request handler. `src/index.js` is only the entry point.
- `src/score.js` and `src/popular.js` are generated copies of the scorer in `worker/badge-worker.js`
  and the name list in `repohunter_guard.py`. After changing either source run
  `python3 scripts/gen_worker_shared.py`.
- `src/guard.js` is a port of `repohunter_guard.py`. `test_mcp_worker.py` runs both over the same
  registry documents and fails on any difference.
- Tests: `python3 -m unittest test_mcp_worker` from the repository root. The endpoint suite needs
  `npm ci` here first; the rest needs only Node.

The SDK in use speaks MCP protocol versions up to 2025-11-25.
