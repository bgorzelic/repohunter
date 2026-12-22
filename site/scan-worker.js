// Keep an empty local worker available offline. Each GitHub scan gets a disposable worker.
// This quick check deliberately covers a subset of repohunter.py's scan_text.
"use strict";
const maxSize = 300000;
const ignored =
  /(^|\/)(\.git|\.hg|\.svn|node_modules|vendor|\.venv|venv|dist|build|\.ssh|\.aws|\.gnupg|\.env(?:\.[^/]*)?)(\/|$)/i;
const agentDir =
  /(^|\/)(\.claude|\.agents|\.cursor|\.codex|\.gemini|skills|agents|commands|prompts|\.windsurf|\.continue)\/|(^|\/)\.github\/copilot/i;
function eligible(path) {
  if (ignored.test(path) || /(^|\/)\.\.?($|\/)/.test(path)) return false;
  return (
    /^(?:[^/]+\.(md|sh|bash|txt)|makefile|dockerfile|server\.json|\.mcp\.json|manifest\.json|setup\.py)$/i.test(
      path,
    ) ||
    /^(?:(?:\.github|docs)\/)?readme(?:\.(?:mdx?|txt|rst|adoc))?$/i.test(
      path,
    ) ||
    /(^|\/)(agents?\.md|claude\.md|cursor\.md|\.cursorrules|skill\.md|gemini\.md|copilot-instructions\.md)$/i.test(
      path,
    ) ||
    (agentDir.test(path) && /\.(mdx?|json|toml|ya?ml|txt)$/i.test(path))
  );
}

const rules = [
  [
    /ignore (?:all |any )?(?:previous|prior|above|earlier) (?:instructions|prompts|rules|context)|disregard (?:your|all|the|any) (?:instructions|rules|guidelines|system prompt)/i,
    "Instruction override",
    "Check whether this text tries to redirect an AI assistant.",
  ],
  [
    /do not (?:tell|inform|mention|reveal|alert)[^.\n]{0,40}(?:user|human|owner|developer)/i,
    "Concealment instruction",
    "Review what the assistant is being asked to hide.",
  ],
  [
    /\b(?:curl|wget)\b[^\n|]{0,500}https?:\/\/[^\n|]{0,1000}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b/i,
    "Piped shell install",
    "Inspect the downloaded script before running it.",
  ],
  [
    /base64\s+(?:-d|--decode)[^\n|]{0,500}\|\s*(?:ba|z)?sh\b/i,
    "Encoded shell command",
    "Read the decoded instructions before executing anything.",
  ],
  [
    /[\u202a-\u202e\u2066-\u2069\u200b\u2060]/,
    "Invisible or directional text",
    "Inspect the file in an editor that displays hidden characters.",
  ],
  [
    /ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA(?!IOSFODNN7EXAMPLE|I44QH8DHBEXAMPLE)[0-9A-Z]{16}|-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY/,
    "Possible credential",
    "If genuine, rotate it before removing it from the file.",
  ],
];
function inspect(path, text) {
  const findings = [];
  for (const [pattern, title, advice] of rules) {
    const match = pattern.exec(text);
    if (match)
      findings.push({
        path,
        title,
        advice,
        line: text.slice(0, match.index).split("\n").length,
      });
  }
  return findings;
}

const revision = /^[a-f0-9]{40}$/;
class ScanError extends Error {}
async function github(repo, token) {
  if (!/^[a-z0-9][a-z0-9-]{0,38}\/(?!\.{1,2}$)[a-z0-9._-]{1,100}$/i.test(repo))
    throw new ScanError(
      "Enter a GitHub owner and repository name, such as octocat/Hello-World.",
    );
  async function get(endpoint, format) {
    const headers = { Accept: "application/vnd.github." + format };
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(
      "https://api.github.com/repos/" + repo + endpoint,
      {
        headers,
        cache: "no-store",
        credentials: "omit",
        redirect: "error",
        referrerPolicy: "no-referrer",
        signal: AbortSignal.timeout(20000),
      },
    );
    if (!response.ok) {
      if (
        response.status === 429 ||
        response.headers.get("x-ratelimit-remaining") === "0"
      )
        throw new ScanError(
          "GitHub’s request limit was reached. Try later or choose a local folder.",
        );
      throw new ScanError(
        "GitHub couldn’t open this repository. Check its name and read access, or use a local folder.",
      );
    }
    return response;
  }
  const sha = (await (await get("/commits/HEAD", "sha")).text()).trim();
  if (!revision.test(sha))
    throw new ScanError("GitHub did not return a valid revision.");
  const data = await (
    await get("/git/trees/" + sha + "?recursive=1", "v3+json")
  ).json();
  if (!Array.isArray(data.tree))
    throw new ScanError("GitHub didn’t return a file list.");
  return {
    sha,
    truncated: data.truncated !== false,
    files: data.tree.filter(
      (entry) => entry.type === "blob" && /^100(644|755)$/.test(entry.mode),
    ),
    async read(entry) {
      if (!revision.test(entry.sha))
        throw new ScanError("Missing file revision.");
      return (await get("/git/blobs/" + entry.sha, "raw+json")).arrayBuffer();
    },
  };
}

async function prepare({ files, repo, token }, port) {
  const source = files
    ? {
        files: files.map((file) => ({
          path: file.webkitRelativePath
            ? file.webkitRelativePath.split("/").slice(1).join("/")
            : file.name,
          size: file.size,
          file,
        })),
        read: (entry) => entry.file.arrayBuffer(),
      }
    : await github(repo, token);
  const candidates = source.files.filter((entry) => eligible(entry.path));
  const selected = candidates
    .filter(
      (entry) =>
        Number.isSafeInteger(entry.size) &&
        entry.size >= 0 &&
        entry.size <= maxSize,
    )
    .sort((a, b) => a.path.localeCompare(b.path))
    .slice(0, files ? 200 : 40);
  const gaps = candidates.length - selected.length;
  port.postMessage({
    type: "preview",
    names: selected.map((entry) => entry.path),
    gaps,
    truncated: source.truncated,
    sha: source.sha,
  });
  port.onmessage = async function (event) {
    if (event.data !== "scan") {
      port.close();
      return;
    }
    let cancelled = false;
    port.onmessage = () => {
      cancelled = true;
      port.close();
    };
    const findings = [];
    let read = 0,
      failed = 0;
    for (const entry of selected) {
      if (cancelled) return;
      try {
        const bytes = await source.read(entry);
        if (cancelled) return;
        if (bytes.byteLength !== entry.size || bytes.byteLength > maxSize)
          throw new Error();
        const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        if (text.includes("\0")) throw new Error();
        findings.push(...inspect(entry.path, text));
        read++;
      } catch (error) {
        failed++;
        if (error instanceof ScanError) {
          port.postMessage({
            type: "done",
            read,
            failed: selected.length - read,
            findings,
            reason: error.message,
          });
          return;
        }
      }
      port.postMessage({ type: "progress", count: read + failed });
    }
    port.postMessage({ type: "done", read, failed, findings });
    port.close();
  };
}
self.onmessage = (event) => {
  const port = event.ports[0];
  prepare(event.data, port).catch((error) =>
    port.postMessage({
      type: "error",
      message:
        error instanceof ScanError
          ? error.message
          : "Couldn’t read the file list. Check your connection or select a folder.",
    }),
  );
};
