// Package-name guard for the hosted MCP worker. A port of repohunter_guard.py: same questions, same
// verdicts, same reasons. test_mcp_worker.py runs both over the same registry documents and fails
// on any difference, so change the two together.
import DATA from "./popular.js";

const { popular: POPULAR, affixes: AFFIXES, newDays: NEW_DAYS, lookalikeNewDays: LOOKALIKE_NEW_DAYS,
  minLookalikeLen: MIN_LOOKALIKE_LEN, releaseCooldownDays: RELEASE_COOLDOWN_DAYS } = DATA;

export class NotFound extends Error {}
export class TooLarge extends Error {}

const PYPI = (name) => "https://pypi.org/pypi/" + encodeURIComponent(name) + "/json";
const NPM = (name) => "https://registry.npmjs.org/" + encodeURIComponent(name).replace(/^%40/, "@");

function canonical(ecosystem, name) {
  name = (name || "").trim().toLowerCase();
  return ecosystem === "pypi" ? name.replace(/[-_.]+/g, "-") : name;
}

const squash = (name) => name.slice(name.lastIndexOf("/") + 1).toLowerCase().replace(/[^a-z0-9]/g, "");
const strip = (affix) => affix.replace(/^[-.]+|[-.]+$/g, "");

function distanceOne(a, b) {
  if (a === b || Math.abs(a.length - b.length) > 1) return false;
  if (a.length === b.length) {
    const diff = [];
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) diff.push(i);
    if (diff.length === 1) return true;
    return diff.length === 2 && diff[1] === diff[0] + 1 && a[diff[0]] === b[diff[1]] && a[diff[1]] === b[diff[0]];
  }
  const [short, long] = a.length < b.length ? [a, b] : [b, a];
  let i = 0;
  while (i < short.length && short[i] === long[i]) i++;
  return short.slice(i) === long.slice(i + 1);
}

export function lookalike(ecosystem, name) {
  const canon = canonical(ecosystem, name);
  const known = POPULAR[ecosystem] || [];
  if (known.some((k) => canonical(ecosystem, k) === canon)) return null;
  const mine = squash(canon);
  for (const k of known) {
    const theirs = squash(k);
    if (theirs.length < MIN_LOOKALIKE_LEN) continue;
    if (mine === theirs) return { of: k, how: "same letters, different punctuation" };
    if (distanceOne(mine, theirs)) return { of: k, how: "one keystroke apart" };
    for (const affix of AFFIXES) {
      const bare = strip(affix);
      if (mine === bare + theirs || mine === theirs + bare)
        return { of: k, how: "the popular name with '" + bare + "' added" };
    }
  }
  return null;
}

function daysSince(iso, now) {
  const t = Date.parse((iso || "").slice(0, 19) + "Z");
  return isFinite(t) ? Math.max(0, Math.floor((now - t) / 86400000)) : null;
}

// Python sorts (time, version) tuples; compare the same way so both pick the same release.
const byTimeThenVersion = (x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0);

function releaseFacts(previous, newCode, publisherChange, latestWhen, now) {
  return {
    latest_published: latestWhen ? latestWhen.slice(0, 10) : null,
    latest_age_days: latestWhen ? daysSince(latestWhen, now) : null,
    previous_version: previous, new_install_code: newCode, publisher_change: publisherChange,
  };
}

async function pypiFacts(name, fetchJSON, now) {
  const doc = await fetchJSON(PYPI(name));
  const info = doc.info || {};
  const uploads = [];
  for (const files of Object.values(doc.releases || {}))
    for (const f of files || []) {
      const u = f.upload_time_iso_8601 || f.upload_time;
      if (u) uploads.push(u);
    }
  uploads.sort();
  const latest = doc.urls || [];
  const sourceOnly = latest.length > 0 && !latest.some((f) => f.packagetype === "bdist_wheel");
  const shown = info.name || name;
  // Each release: when its first file was uploaded, and whether it has a wheel. Fully yanked
  // releases are skipped: pip will not pick them.
  const when = {};
  for (const [version, files] of Object.entries(doc.releases || {})) {
    const live = (files || []).filter((f) => !f.yanked);
    const times = live.map((f) => f.upload_time_iso_8601 || f.upload_time || "").filter((t) => t).sort();
    if (times.length) when[version] = [times[0], live.some((f) => f.packagetype === "bdist_wheel")];
  }
  const current = info.version == null ? null : info.version;
  const latestWhen = (when[current] || [null])[0];
  const earlier = Object.entries(when).filter(([, [t]]) => latestWhen && t < latestWhen)
    .map(([v, [t]]) => [t, v]).sort(byTimeThenVersion);
  const previous = earlier.length ? earlier[earlier.length - 1][1] : null;
  const newCode = previous && latest.length && sourceOnly && when[previous][1]
    ? ["build script (the release has no wheel; " + previous + " had one)"] : [];
  return {
    registry_name: shown, latest_version: current,
    first_published: uploads.length ? uploads[0].slice(0, 10) : null,
    age_days: uploads.length ? daysSince(uploads[0], now) : null,
    runs_code_on_install: sourceOnly,
    install_detail: sourceOnly ? "latest release has no wheel, so installing runs its build script" : null,
    url: "https://pypi.org/project/" + shown + "/",
    ...releaseFacts(previous, newCode, null, latestWhen, now),
  };
}

const npmHooks = (manifest) => ["preinstall", "install", "postinstall"].filter((h) => (manifest.scripts || {})[h]);

async function npmFacts(name, fetchJSON, now) {
  const doc = await fetchJSON(NPM(name));
  const versions = doc.versions || {};
  if (!Object.keys(versions).length) throw new NotFound(name); // unpublished: nothing can be installed
  const latest = (doc["dist-tags"] || {}).latest;
  const manifest = versions[latest] || {};
  const hooks = npmHooks(manifest);
  const times = doc.time || {};
  const created = times.created;
  const latestWhen = times[latest];
  const earlier = Object.entries(times)
    .filter(([v, t]) => Object.prototype.hasOwnProperty.call(versions, v) && v !== latest && t && latestWhen && t < latestWhen)
    .map(([v, t]) => [t, v]).sort(byTimeThenVersion);
  const previous = earlier.length ? earlier[earlier.length - 1][1] : null;
  const before = hooksOf(versions, previous);
  const newCode = previous ? hooks.filter((h) => !before.includes(h)) : [];
  const who = [previous, latest].map((v) => ((versions[v] || {})._npmUser || {}).name);
  const change = previous && who.every((w) => w) && who[0] !== who[1] ? { from: who[0], to: who[1] } : null;
  const shown = doc.name || name;
  return {
    registry_name: shown, latest_version: latest == null ? null : latest,
    first_published: created ? created.slice(0, 10) : null,
    age_days: created ? daysSince(created, now) : null,
    runs_code_on_install: hooks.length > 0,
    install_detail: hooks.length ? "runs " + hooks.join(", ") + " script on install" : null,
    url: "https://www.npmjs.com/package/" + shown,
    ...releaseFacts(previous, newCode, change, latestWhen, now),
    age_unread: !!doc.repohunter_too_large,
  };
}

const hooksOf = (versions, v) => (v ? npmHooks(versions[v] || {}) : []);

// One package, one registry. `checked` is false when the registry could not be read; never a GO.
export async function checkPackage(ecosystem, name, fetchJSON, now = Date.now()) {
  ecosystem = (ecosystem || "").toLowerCase();
  const out = { ecosystem, name, checked: false, exists: null, verdict: "MAYBE", reasons: [], lookalike: null };
  if (ecosystem !== "pypi" && ecosystem !== "npm") {
    out.reasons.push("unknown registry '" + ecosystem + "': use pypi or npm");
    return out;
  }
  if (!/^(@[\w.-]+\/)?[\w.-]+$/.test(name || "")) {
    out.verdict = "SKIP";
    out.reasons = ["'" + name + "' is not a valid package name"];
    return out;
  }
  const like = (out.lookalike = lookalike(ecosystem, name));
  let facts;
  try {
    facts = await (ecosystem === "pypi" ? pypiFacts : npmFacts)(name, fetchJSON, now);
  } catch (e) {
    if (e instanceof NotFound) {
      Object.assign(out, { checked: true, exists: false, verdict: "SKIP" });
      out.reasons.push("No package named '" + name + "' on " + ecosystem + ". The name may be invented.");
      if (like) out.reasons.push("Did you mean '" + like.of + "'?");
      return out;
    }
    out.reasons.push("Could not read the registry. Not checked: this is not a clean result.");
    return out;
  }
  const unread = facts.age_unread;
  delete facts.age_unread;
  Object.assign(out, facts, { checked: true, exists: true });
  [out.reasons, out.verdict] = judge(facts, like, unread);
  return out;
}

// Reasons and verdict for a package that exists. Same wording as _judge in repohunter_guard.py.
function judge(facts, like, unread) {
  const reasons = [];
  const age = facts.age_days, freshAge = facts.latest_age_days;
  const young = age !== null && age < NEW_DAYS;
  const fresh = freshAge !== null && freshAge < RELEASE_COOLDOWN_DAYS;
  const latest = facts.latest_version, previous = facts.previous_version;
  const newCode = facts.new_install_code, change = facts.publisher_change;
  if (like) reasons.push("Name is close to the popular package '" + like.of + "' (" + like.how + ").");
  if (young) reasons.push("First published " + age + " day(s) ago (" + facts.first_published + ").");
  if (facts.runs_code_on_install) reasons.push("Installing it runs code: " + facts.install_detail + ".");
  if (fresh && !young)
    reasons.push("Latest version " + latest + " was published " + freshAge + " day(s) ago (" + facts.latest_published +
      "). Hijacked maintainer accounts publish poisoned releases of real packages; " +
      (previous ? "pin " + previous + " until this one is " + RELEASE_COOLDOWN_DAYS + " days old"
        : "wait until it is " + RELEASE_COOLDOWN_DAYS + " days old") + ".");
  if (newCode.length)
    reasons.push("Version " + latest + " adds install-time code that " + previous + " did not run: " + newCode.join(", ") + ".");
  if (change)
    reasons.push("Version " + latest + " was published by the npm account '" + change.to + "'; " + previous +
      " was published by '" + change.from + "'.");
  if (age === null)
    reasons.push(unread
      ? "The registry record is too large to read here, so its age is not checked."
      : "The registry gave no first-publish date, so its age is not checked.");
  else if (freshAge === null)
    reasons.push("The registry gave no publish date for version " + latest + ", so its release age is not checked.");
  if (like && age !== null && age < LOOKALIKE_NEW_DAYS) {
    reasons.push("A young package with a near-copy name is the typosquat pattern.");
    return [reasons, "SKIP"];
  }
  if (fresh && newCode.length && previous) {
    reasons.push("A days-old release that adds install-time code is how hijacked-account releases spread. Install " +
      previous + " instead, or wait.");
    return [reasons, "SKIP"];
  }
  if (like || young || fresh || newCode.length || change || facts.runs_code_on_install || age === null || freshAge === null)
    return [reasons, "MAYBE"];
  reasons.push("Exists, first published " + facts.first_published + ", latest version " + latest + " published " +
    facts.latest_published + ", no near-copy name, no install-time code.");
  return [reasons, "GO"];
}

// No registry named: check both and report where the name exists (or both misses), as the CLI does.
export async function checkEverywhere(name, registry, fetchJSON, now) {
  if (registry) return [await checkPackage(registry, name, fetchJSON, now)];
  const both = await Promise.all(["pypi", "npm"].map((e) => checkPackage(e, name, fetchJSON, now)));
  const found = both.filter((r) => r.exists || !r.checked);
  return found.length ? found : both;
}

const CAP = 16 * 1024 * 1024; // a Worker has 128 MB; npm's record for a long-lived package passes 30 MB

async function readCapped(response) {
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > CAP) {
      await reader.cancel();
      throw new TooLarge("registry response larger than " + CAP + " bytes");
    }
    chunks.push(value);
  }
  const all = new Uint8Array(size);
  let at = 0;
  for (const c of chunks) { all.set(c, at); at += c.byteLength; }
  return JSON.parse(new TextDecoder().decode(all));
}

// The fetch the Worker uses. An npm record over the cap is replaced by its small "latest" record,
// which still shows that the package exists and whether installing runs code, but not its age.
export function registryFetch(fetchImpl = fetch) {
  const get = async (url) => {
    const r = await fetchImpl(url, { headers: { "User-Agent": "RepoHunter-guard/0.1", Accept: "application/json" } });
    if (r.status === 404) throw new NotFound(url);
    if (!r.ok) throw new Error("registry answered " + r.status);
    return readCapped(r);
  };
  return async (url) => {
    try {
      return await get(url);
    } catch (e) {
      if (!(e instanceof TooLarge) || !url.startsWith("https://registry.npmjs.org/")) throw e;
      const latest = await get(url + "/latest");
      return { name: latest.name, "dist-tags": { latest: latest.version }, versions: { [latest.version]: latest },
        time: {}, repohunter_too_large: true };
    }
  };
}
