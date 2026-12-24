// Offline integration gate. Same opt-in Chromium driver as test_cycle_browser.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import {
  mkdtempSync,
  mkdirSync,
  writeFileSync,
  readFileSync,
  existsSync,
} from "node:fs";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { execFileSync, spawn } from "node:child_process";
import { once } from "node:events";
const library = process.env.REPOHUNTER_PLAYWRIGHT;
test(
  "approve independent work, watch real branches, reject scope drift and reopen a receipt",
  { skip: !library },
  async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const dir = mkdtempSync(
      join(process.env.REPOHUNTER_CYCLE_DIR || tmpdir(), "bench-"),
    );
    const repo = join(dir, "shop");
    mkdirSync(repo);
    const git = (cwd, ...args) =>
      execFileSync(
        "git",
        [
          "-c",
          "user.name=Fixture",
          "-c",
          "user.email=fixture@example.invalid",
          "-c",
          "core.hooksPath=/dev/null",
          "-c",
          "commit.gpgsign=false",
          ...args,
        ],
        { cwd, stdio: "pipe", encoding: "utf8" },
      ).trim();
    const [bin, ...prefix] = process.env.REPOHUNTER_CLI
      ? [process.env.REPOHUNTER_CLI]
      : ["python3", "-B", resolve("repohunter.py")];
    const cli = (...args) =>
      execFileSync(bin, [...prefix, ...args], {
        cwd: repo,
        stdio: "pipe",
        encoding: "utf8",
      });
    git(repo, "init", "-b", "main");
    const files = {
      "cart.py": "import price\n",
      "price.py": "rate = 1\n",
      "entry.py": "import cart\nimport tax\n",
      "tax.py": "rate = 2\n",
    };
    for (const [name, source] of Object.entries(files))
      writeFileSync(join(repo, name), source);
    git(repo, "add", "--", ...Object.keys(files));
    git(repo, "commit", "-m", "test: baseline");
    const base = git(repo, "rev-parse", "HEAD");
    cli("diligence", "--repo", ".", "-o", "../before.html");
    const browser = await chromium.launch({
      headless: true,
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    });
    try {
      const p = await browser.newPage({ reducedMotion: "reduce" });
      const errors = [];
      p.on("pageerror", (e) => errors.push(e.message));
      await p.route(/^https?:/, (r) => {
        errors.push("network");
        return r.abort();
      });
      p.setDefaultTimeout(8000);
      const el = (s) => p.locator(s);
      const save = async (s) => {
        const [d] = await Promise.all([p.waitForEvent("download"), p.click(s)]);
        const file = join(dir, d.suggestedFilename());
        await d.saveAs(file);
        return file;
      };
      console.log("Fixture", dir);
      await p.goto(pathToFileURL(join(dir, "before.html")).href);
      await p.click("#dd-back");
      await p.click("#more-menu > summary");
      await el("#work-open").press("Enter");
      assert.equal(
        await el("#work-title").evaluate((e) => e === document.activeElement),
        true,
      );
      assert.equal(await el("#work-tasks article").count(), 2);
      assert.equal(await el('#work-list [data-state="Blocked"]').count(), 1);
      assert.ok(await el("#work-save").isDisabled());
      await p.check("#work-approve");
      await el("#work-tasks select").first().selectOption("ChatGPT");
      assert.ok(await el("#work-save").isDisabled());
      await p.check("#work-approve");
      const f = await save("#work-save"),
        bytes = readFileSync(f),
        batch = JSON.parse(bytes);
      assert.equal(batch.tasks[0].agent, "ChatGPT");
      const pin = createHash("sha256").update(bytes).digest("hex");
      assert.ok((await el("#work-commands").textContent()).includes(pin));
      const args = [
        "workbench",
        "--repo",
        ".",
        "--out",
        "../workbench",
        "--batch",
        f,
        "--pin",
        pin,
      ];
      assert.match(cli(...args, "--prepare"), /prepared/);
      const task = (i) => join(dir, "workbench", "task-" + i, "checkout");
      const monitor = spawn(bin, [...prefix, ...args, "--watch"], {
        cwd: repo,
        stdio: ["ignore", "pipe", "pipe"],
      });
      let status = "";
      monitor.stdout.on("data", (s) => {
        status += s;
      });
      const wait = async (regex) => {
        for (
          let i = 0;
          i < 200 && !regex.test(status) && monitor.exitCode === null;
          i++
        )
          await new Promise((resolve) => setTimeout(resolve, 100));
        assert.match(status, regex);
      };
      let report;
      try {
        await wait(/task-2 .*pending/);
        const selected = batch.tasks[0].plan.scope.selected;
        writeFileSync(
          join(task(1), selected),
          files[selected] + "discount = 10\n",
        );
        git(task(1), "commit", "-m", "fix: discount", "--", selected);
        const head = git(task(1), "rev-parse", "HEAD");
        report = join(task(1), "..", head + ".html");
        writeFileSync(join(task(2), "entry.py"), "import tax\n");
        git(task(2), "commit", "-m", "test: outside scope", "--", "entry.py");
        await wait(/task-1 .*observed/);
        await wait(/task-2 .*rejected/);
        assert.ok(existsSync(report));
        assert.equal(
          existsSync(
            join(task(2), "..", git(task(2), "rev-parse", "HEAD") + ".html"),
          ),
          false,
        );
      } finally {
        if (monitor.exitCode === null) {
          const exit = once(monitor, "exit");
          monitor.kill("SIGTERM");
          await exit;
        }
      }
      assert.equal(git(repo, "status", "--porcelain"), "");
      assert.equal(git(repo, "rev-parse", "HEAD"), base);
      await p.goto(pathToFileURL(report).href);
      await p.click("#cycle-result summary");
      const receipt = await save("#cycle-export");
      await p.click("#more-menu > summary");
      await p.click("#work-open");
      await p.click("#work-history summary");
      await p.setInputFiles("#work-files", receipt);
      await el("#work-records article").waitFor();
      assert.match(await el("#work-records").innerText(), /current/);
      assert.match(await el("#work-records").innerText(), /Follow-up needed/);
      await p.setInputFiles("#work-files", receipt);
      await p.getByText(/No receipts added/).waitFor();
      assert.equal(await el("#work-records article").count(), 1);
      assert.deepEqual(errors, []);
    } finally {
      await browser.close();
    }
  },
);
