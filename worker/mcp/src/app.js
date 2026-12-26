/**
 * RepoHunter hosted MCP endpoint (Cloudflare Worker).
 *
 * The local `repohunter-mcp` server runs on the user's machine over stdio, which chat products that
 * only reach public HTTPS servers cannot use. This Worker serves the checks that need nothing but
 * public data, over MCP streamable HTTP at /mcp:
 *
 *   check_repo      verdict and score for one public GitHub repository
 *   compare_repos   the same for two or three, side by side
 *   check_package   does a PyPI or npm package name exist, is it a near-copy, is it or its latest release brand new
 *
 * Read-only, no sign-in, no state: each request builds its own server. Nothing about the caller is
 * stored. Optional GITHUB_TOKEN secret raises GitHub's rate limit. MIT (c) 2026 Brian Gorzelic.
 */
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import { z } from "zod";
import { score, apiJSON } from "./score.js";
import { checkEverywhere, registryFetch } from "./guard.js";

export const VERSION = "0.13.1";
const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?\/[a-z0-9._-]{1,100}$/i;
const MAX_BODY = 64 * 1024;
const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "POST, OPTIONS",
  "access-control-allow-headers": "content-type, accept, mcp-protocol-version, mcp-session-id, mcp-method, mcp-name",
  "x-content-type-options": "nosniff",
};
const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true };
const INSTRUCTIONS =
  "RepoHunter checks public open-source code before someone builds on it or installs it. " +
  "Use check_repo before recommending a GitHub repository as a dependency, compare_repos to choose " +
  "between candidates, and check_package before suggesting a pip or npm install command. " +
  "Verdicts are GO, MAYBE or SKIP. They are a heuristic read of public metadata, not a security audit: " +
  "say so when you report one, and give the reasons with it.";

// Accepts owner/name or a github.com link and returns owner/name, or null.
export function slugOf(text) {
  let s = String(text || "").trim().replace(/^https?:\/\/(www\.)?github\.com\//i, "").replace(/\.git$/i, "");
  s = s.split(/[?#]/)[0].split("/").slice(0, 2).join("/");
  return SLUG_RE.test(s) && !/\/\.{1,2}$/.test(s) ? s : null;
}

async function repoReport(text, env, fetchImpl) {
  const slug = slugOf(text);
  if (!slug) return { repo: String(text).slice(0, 140), found: false, error: "Not a GitHub repository. Use owner/name." };
  const headers = { "User-Agent": "RepoHunter-MCP", Accept: "application/vnd.github+json" };
  if (env && env.GITHUB_TOKEN) headers.Authorization = "Bearer " + env.GITHUB_TOKEN;
  let r;
  try {
    r = await fetchImpl("https://api.github.com/repos/" + slug, { headers, cf: { cacheTtl: 1800, cacheEverything: true } });
  } catch (e) {
    return { repo: slug, found: false, error: "Could not reach GitHub. Not checked." };
  }
  if (r.status === 404) return { repo: slug, found: false, error: "No public repository with that name." };
  if (!r.ok) {
    console.error("github answered", r.status); // status only: no repository name is logged
    const limited = r.status === 429 || (r.status === 403 && r.headers.get("x-ratelimit-remaining") === "0");
    return { repo: slug, found: false, error: limited ? "GitHub's rate limit is used up. Not checked; try again later." : "GitHub answered " + r.status + ". Not checked." };
  }
  const m = await r.json();
  return { found: true, ...apiJSON(m, score(m)), report: "https://repohunter.dev/r/" + m.full_name };
}

const text = (value) => ({ type: "text", text: JSON.stringify(value) });

const REPORT = {
  repo: z.string(), found: z.boolean(), error: z.string().optional(),
  url: z.string().optional(), description: z.string().nullable().optional(), homepage: z.string().nullable().optional(),
  stars: z.number().optional(), forks: z.number().optional(), open_issues: z.number().optional(),
  language: z.string().nullable().optional(), license: z.string().nullable().optional(),
  topics: z.array(z.string()).optional(), created: z.string().optional(), last_push: z.string().optional(),
  archived: z.boolean().optional(), verdict: z.enum(["GO", "MAYBE", "SKIP"]).optional(),
  scores: z.object({ overall: z.number(), popularity: z.number(), freshness: z.number(), health: z.number(), maturity: z.number() }).optional(),
  note: z.string().optional(), report: z.string().optional(),
};
const PACKAGE = z.object({
  ecosystem: z.string(), name: z.string(), checked: z.boolean(), exists: z.boolean().nullable(),
  verdict: z.enum(["GO", "MAYBE", "SKIP"]), reasons: z.array(z.string()),
  lookalike: z.object({ of: z.string(), how: z.string() }).nullable(),
  registry_name: z.string().optional(), latest_version: z.string().nullable().optional(),
  first_published: z.string().nullable().optional(), age_days: z.number().nullable().optional(),
  runs_code_on_install: z.boolean().optional(), install_detail: z.string().nullable().optional(), url: z.string().optional(),
  latest_published: z.string().nullable().optional(), latest_age_days: z.number().nullable().optional(),
  previous_version: z.string().nullable().optional(), new_install_code: z.array(z.string()).optional(),
  publisher_change: z.object({ from: z.string(), to: z.string() }).nullable().optional(),
});

export function buildServer(env, fetchImpl = fetch) {
  const server = new McpServer({ name: "repohunter", title: "RepoHunter", version: VERSION }, { instructions: INSTRUCTIONS });

  server.registerTool("check_repo", {
    title: "Check a GitHub repository",
    description: "Use this before recommending or building on a public GitHub repository. Returns a GO, MAYBE or SKIP " +
      "verdict with a 0-100 score split into popularity, freshness, health and maturity, plus stars, licence, last push " +
      "and whether it is archived. A heuristic read of public metadata, not a security audit.",
    inputSchema: { repo: z.string().min(3).max(200).describe("owner/name, or a github.com link") },
    outputSchema: REPORT,
    annotations: READ_ONLY,
  }, async ({ repo }) => {
    const out = await repoReport(repo, env, fetchImpl);
    return { content: [text(out)], structuredContent: out, isError: !out.found };
  });

  server.registerTool("compare_repos", {
    title: "Compare GitHub repositories",
    description: "Use this to choose between two or three public GitHub repositories that do the same job. Returns the " +
      "check_repo result for each, in the order given, so the verdicts and scores can be set side by side.",
    inputSchema: { repos: z.array(z.string().min(3).max(200)).min(2).max(3).describe("Two or three of: owner/name, or a github.com link") },
    outputSchema: { repos: z.array(z.object(REPORT)) },
    annotations: READ_ONLY,
  }, async ({ repos }) => {
    const out = { repos: await Promise.all(repos.map((r) => repoReport(r, env, fetchImpl))) };
    return { content: [text(out)], structuredContent: out };
  });

  server.registerTool("check_package", {
    title: "Check a package name",
    description: "Use this before suggesting a pip or npm install command. Reads the registry only and never installs. " +
      "Says whether the package exists (an invented name is SKIP), whether its name is a near-copy of a well-known " +
      "package, whether it was first published in the last 30 days, whether installing it runs code, whether its latest " +
      "release is under 7 days old (and which version to pin instead), and whether that release adds install-time code " +
      "or comes from a different npm publishing account than the one before.",
    inputSchema: {
      name: z.string().min(1).max(214).describe("The package name exactly as it would be installed"),
      registry: z.enum(["pypi", "npm"]).optional().describe("Leave out to check both registries"),
    },
    outputSchema: { results: z.array(PACKAGE) },
    annotations: READ_ONLY,
  }, async ({ name, registry }) => {
    const out = { results: await checkEverywhere(name, registry, registryFetch(fetchImpl)) };
    return { content: [text(out)], structuredContent: out };
  });

  return server;
}

const plain = (body, status, extra) => new Response(body, { status, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store", ...CORS, ...extra } });
const rpcError = (status, message, extra) => new Response(JSON.stringify({ jsonrpc: "2.0", error: { code: -32000, message }, id: null }),
  { status, headers: { "content-type": "application/json", ...CORS, ...extra } });

export async function handle(request, env, fetchImpl = fetch) {
  const url = new URL(request.url);
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (url.pathname === "/health") return plain("ok", 200);
  // OpenAI's domain check asks for one exact token as plain text. Set it with a plain variable.
  if (url.pathname === "/.well-known/openai-apps-challenge")
    return env && env.OPENAI_APPS_CHALLENGE ? plain(String(env.OPENAI_APPS_CHALLENGE), 200) : plain("not configured", 404);
  if (url.pathname !== "/mcp")
    return plain("RepoHunter MCP endpoint. Connect an MCP client to /mcp. https://repohunter.dev", 404);
  // Stateless: there is no session to stream to or to end, so only POST is served.
  if (request.method !== "POST") return rpcError(405, "Method not allowed. POST JSON-RPC to /mcp.", { allow: "POST, OPTIONS" });
  if (Number(request.headers.get("content-length") || 0) > MAX_BODY) return rpcError(413, "Request too large.");
  const server = buildServer(env, fetchImpl);
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
  try {
    await server.connect(transport);
    const response = await transport.handleRequest(request);
    const headers = new Headers(response.headers);
    for (const [k, v] of Object.entries(CORS)) headers.set(k, v);
    return new Response(response.body, { status: response.status, headers });
  } catch (e) {
    console.error("mcp", e && e.message);
    return rpcError(500, "Internal error.");
  }
}
