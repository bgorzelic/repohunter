"use strict";
(() => {
  const el = (id) => document.getElementById(id);
  const text = (id, value) => {
    el(id).textContent = value;
  };
  const modes = ["local", "public", "private"];
  let mode, remoteWorker, channel, expiry, count, incomplete;
  const localWorker = new Worker("/scan-worker.js");
  localWorker.onerror = () =>
    clear("The scanner couldn’t load. Reconnect and refresh this page.");

  function release() {
    clearTimeout(expiry);
    if (channel) {
      channel.postMessage("cancel");
      channel.close();
      channel = null;
    }
    remoteWorker?.terminate();
    remoteWorker = null;
    for (const id of ["repo", "token", "directory", "files"]) el(id).value = "";
  }

  function clear(message = "") {
    release();
    for (const id of [
      "stage",
      "coverage",
      "warning",
      "names",
      "paths",
      "findings",
    ])
      text(id, "");
    el("selection").open = false;
    el("work").hidden = el("selection").hidden = el("scan").hidden = true;
    el("chooser").hidden = false;
    text("status", message);
    if (message) el("status").focus();
  }

  function select(next) {
    clear();
    mode = next;
    for (const id of modes)
      el(id).setAttribute("aria-pressed", String(id === mode));
    el("folder").hidden = mode !== "local";
    el("remote").hidden = mode === "local";
    el("access").hidden = mode !== "private";
    text("origin", mode === "local" ? "Folder" : "GitHub");
    text(
      "privacy",
      mode === "local"
        ? "The picker exposes file names, including untracked files. Review the list before any file is read."
        : "Your browser contacts GitHub directly. The scan stays out of this page’s URL and browser storage.",
    );
    text(
      "remote-title",
      mode === "private"
        ? "Scan a private repository"
        : "Scan a public repository",
    );
  }
  for (const id of modes)
    el(id).onclick = () => {
      if (mode !== id) select(id);
    };
  function initial() {
    select(
      modes.includes(location.hash.slice(1)) ? location.hash.slice(1) : "local",
    );
  }
  initial();
  document.querySelector('a[href="#local"]').onclick = () => select("local");
  window.addEventListener("hashchange", initial);
  window.addEventListener("pagehide", () => clear());
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) initial();
  });
  el("cancel").onclick = () => {
    clear("Scan cleared.");
    el(mode).focus();
  };

  function stage(title) {
    text("stage", title);
    el("stage").focus();
  }
  function receive(data) {
    if (data.type === "error") {
      clear(data.message);
      el("status").focus();
      return;
    }
    if (data.type === "preview") {
      count = data.names.length;
      incomplete = data.truncated || data.gaps > 0;
      text(
        "coverage",
        (data.sha
          ? "GitHub commit " + data.sha.slice(0, 12)
          : "On this device") +
          " · " +
          count +
          " files selected. No contents read yet.",
      );
      text(
        "warning",
        [
          data.truncated ? "GitHub returned a partial file list." : "",
          data.gaps
            ? data.gaps + " eligible files omitted by size or count limits."
            : "",
        ]
          .join(" ")
          .trim(),
      );
      if (!count) {
        release();
        stage("No eligible files to scan");
        text("cancel", "Choose another source");
        return;
      }
      text("names", "Review selected files (" + count + ")");
      for (const name of data.names) {
        const item = document.createElement("li");
        item.textContent = name;
        el("paths").append(item);
      }
      el("selection").hidden = el("scan").hidden = false;
      text("status", "Preview expires in five minutes.");
      stage("Ready to scan?");
    } else if (data.type === "progress") {
      text("status", "Checked " + data.count + " of " + count + " files.");
    } else if (data.type === "done") {
      release();
      text("status", "");
      text(
        "coverage",
        el("coverage").textContent.split(" · ")[0] +
          " · " +
          data.read +
          " of " +
          count +
          " selected files scanned · " +
          data.findings.length +
          " matches",
      );
      const partial = incomplete || data.failed > 0;
      if (data.failed)
        el("warning").append(
          " " +
            data.failed +
            " selected files could not be checked. " +
            (data.reason || ""),
        );
      el("warning").append(
        " These checks can miss risks. Review matches in context.",
      );
      for (const { path, line, title, advice } of data.findings) {
        const card = document.createElement("article");
        for (const [tag, value] of [
          ["h3", title],
          ["code", path + " · line " + line],
          ["p", advice],
        ]) {
          const child = document.createElement(tag);
          child.textContent = value;
          card.append(child);
        }
        el("findings").append(card);
      }
      text("cancel", "Clear results");
      stage(
        partial
          ? "Incomplete scan"
          : data.findings.length
            ? "Review these matches"
            : "No patterns matched in the files checked",
      );
    }
  }

  function start(input) {
    clear();
    el("chooser").hidden = true;
    el("work").hidden = false;
    text("cancel", "Cancel and clear");
    stage("Checking the file list…");
    expiry = setTimeout(
      () => clear("Preview expired. Select the source again."),
      300000,
    );
    const { port1, port2 } = new MessageChannel();
    channel = port1;
    port1.onmessage = (event) => {
      if (channel === port1) receive(event.data);
    };
    let worker = localWorker;
    if (!input.files) {
      remoteWorker = worker = new Worker("/scan-worker.js");
      worker.onerror = () => {
        if (worker === remoteWorker)
          clear("The GitHub scan couldn’t start. Refresh to try again.");
      };
    }
    worker.postMessage(input, [port2]);
  }
  el("scan").onclick = () => {
    el("scan").hidden = true;
    el("selection").open = false;
    text("status", "Checking selected files…");
    text("coverage", el("coverage").textContent.split(" · ")[0]);
    stage("Scanning in this tab…");
    clearTimeout(expiry);
    expiry = setTimeout(
      () => clear("Scan timed out and was cleared. Try a smaller selection."),
      300000,
    );
    channel.postMessage("scan");
  };
  el("choose").hidden = !("webkitdirectory" in el("directory"));
  for (const [button, input] of [
    ["choose", "directory"],
    ["individual", "files"],
  ]) {
    el(button).onclick = () => el(input).click();
    el(input).onchange = () => {
      const files = Array.from(el(input).files);
      if (files.length) start({ files });
    };
  }
  el("preview").onclick = () => {
    const repo = el("repo")
      .value.trim()
      .replace(/^https:\/\/github\.com\//i, "")
      .replace(/\/$/, "")
      .replace(/\.git$/i, "");
    const token = mode === "private" ? el("token").value.trim() : "";
    el("token").value = "";
    if (mode === "private" && !/^github_pat_[a-zA-Z0-9_]{22,}$/.test(token)) {
      text("status", "Use a fine-grained GitHub token for this repository.");
      el("token").focus();
      return;
    }
    start({ repo, token });
  };
  for (const id of ["repo", "token"])
    el(id).onkeydown = (e) => {
      if (e.key === "Enter") el("preview").click();
    };
})();
