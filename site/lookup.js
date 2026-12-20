"use strict";

// Only explicit form submission supplies a credential. Never include it in an
// error, URL, public lookup, browser storage or a subsequent request.
function validRepository(slug) {
  const match =
    /^([a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?)\/([a-z0-9._-]{1,100})$/i.exec(
      slug,
    );
  return !!match && match[2] !== "." && match[2] !== "..";
}

async function fetchMetadata(slug, token) {
  if (!validRepository(slug)) throw new Error("Use owner/name from GitHub.");
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  const headers = { Accept: "application/vnd.github+json" };
  if (token) headers.Authorization = "Bearer " + token;
  let response, repo;
  try {
    response = await fetch("https://api.github.com/repos/" + slug, {
      headers,
      signal: controller.signal,
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      referrerPolicy: "no-referrer",
    });
    if (response.ok) repo = await response.json();
  } catch {
    throw new Error(
      controller.signal.aborted
        ? "GitHub timed out. Try again."
        : "Unable to reach GitHub. Check the current repository name and your connection.",
    );
  } finally {
    clearTimeout(timer);
  }
  if (response.status === 401)
    throw new Error("GitHub rejected the token. Check whether it expired.");
  if (
    response.status === 429 ||
    (response.status === 403 &&
      response.headers.get("x-ratelimit-remaining") === "0")
  )
    throw new Error(
      "GitHub rate limit reached. Try later or run the local report.",
    );
  if (response.status === 403)
    throw new Error(
      "Access denied. Check repository selection, organization approval and Metadata read access.",
    );
  if (response.status === 404)
    throw new Error(
      "Repository not found or unavailable to this account. Check the name and access.",
    );
  if (
    !response.ok ||
    typeof repo?.full_name !== "string" ||
    repo.full_name.toLowerCase() !== slug.toLowerCase() ||
    typeof repo.private !== "boolean"
  )
    throw new Error(
      "GitHub did not confirm this repository. Check its current name.",
    );
  return repo;
}

function privateLookup(slug, message) {
  const main = document.getElementById("main");
  main.replaceChildren(
    document.getElementById("private-template").content.cloneNode(true),
  );
  const form = main.querySelector("form");
  const name = form.querySelector("#private-name");
  const password = form.querySelector("#private-token");
  const submit = form.querySelector("button");
  const status = main.querySelector("#private-status");
  const details = main.querySelector("details");
  name.value = slug;
  window.addEventListener(
    "pagehide",
    () => {
      password.value = "";
      name.value = "";
      main.replaceChildren();
    },
    { once: true },
  );
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
  details.open = !slug;
  main.querySelector("#lookup-title").textContent = slug
    ? "Couldn’t load " + slug
    : "Private repository";
  main.querySelector("#lookup-info").textContent = message;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    const target = name.value.trim();
    const secret = password.value.trim();
    password.value = "";
    if (!validRepository(target) || !secret || /\s/.test(secret)) {
      status.textContent = "Enter owner/name and one GitHub token.";
      return;
    }
    submit.disabled = name.disabled = password.disabled = true;
    status.textContent = "Checking GitHub…";
    try {
      const repo = await fetchMetadata(target, secret);
      showReport(repo, true);
      main.querySelector("h1").focus();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = name.disabled = password.disabled = false;
    }
  });
  details.addEventListener("toggle", () => {
    if (!details.open) password.value = "";
  });
  const copy = main.querySelector("#copy-local");
  copy.onclick = async () => {
    const cmd = main.querySelector("#local-command");
    try {
      await navigator.clipboard.writeText(cmd.textContent);
      copy.textContent = "Copied";
    } catch {
      window.getSelection().selectAllChildren(cmd);
      copy.textContent = "Use copy shortcut";
    }
  };
}

// Same public heuristic as the badge worker. Checked by test_site_content.
function days(iso) {
  const t = Date.parse(iso || "");
  return isFinite(t) ? Math.max(0, Math.floor((Date.now() - t) / 86400000)) : 9999;
}

function score(m) {
  const stars = m.stargazers_count || 0;
  const pop = Math.min(100, Math.round(Math.log10(stars + 1) * 22));
  const fd = days(m.pushed_at);
  const fresh = fd < 30 ? 100 : fd < 90 ? 80 : fd < 365 ? 55 : 25;
  const spdx = (m.license && m.license.spdx_id) || "";
  let health = 70 + (spdx && spdx !== "NOASSERTION" ? 15 : 0) + (stars > 1000 ? 10 : 0) - (m.archived ? 40 : 0);
  health = Math.max(0, Math.min(100, health));
  const age = days(m.created_at);
  const mat = Math.min(100, (age > 365 ? 20 : 5) + Math.min(50, Math.round(Math.log10(stars + 1) * 12)));
  const overall = Math.round(pop * 0.3 + fresh * 0.25 + health * 0.25 + mat * 0.2);
  let verdict = m.archived ? "SKIP" : overall >= 68 ? "GO" : overall >= 45 ? "MAYBE" : "SKIP";
  // A license nobody has identified is never a GO: you can't know you're allowed to ship it.
  if (verdict === "GO" && (!spdx || spdx === "NOASSERTION")) verdict = "MAYBE";
  return { pop, fresh, health, mat, overall, verdict };
}

function apiJSON(m, s) {
  return {
    repo: m.full_name, url: m.html_url, description: m.description || null, homepage: m.homepage || null,
    stars: m.stargazers_count || 0, forks: m.forks_count || 0, open_issues: m.open_issues_count || 0,
    language: m.language || null, license: (m.license && m.license.spdx_id && m.license.spdx_id !== "NOASSERTION") ? m.license.spdx_id : null,
    topics: m.topics || [], created: (m.created_at || "").slice(0, 10), last_push: (m.pushed_at || "").slice(0, 10),
    archived: !!m.archived, verdict: s.verdict,
    scores: { overall: s.overall, popularity: s.pop, freshness: s.fresh, health: s.health, maturity: s.mat },
    note: "Transparent heuristic over live GitHub data — guidance, not a guarantee, and NOT a safety/security rating.",
  };
}
