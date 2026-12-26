// Opt-in browser proof using a real worktree and a local stand-in for Claude.
import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";

const library = process.env.REPOHUNTER_PLAYWRIGHT;
test(
  "local control requires separate approvals and expires passing test evidence after drift",
  { skip: !library },
  async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const dir = realpathSync(
      mkdtempSync(
        join(process.env.REPOHUNTER_CYCLE_DIR || tmpdir(), "control-"),
      ),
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
    git(repo, "init", "-b", "main");
    writeFileSync(join(repo, "cart.py"), "import price\n");
    writeFileSync(join(repo, "price.py"), "rate = 1\n");
    writeFileSync(
      join(repo, "test_rate.py"),
      `from pathlib import Path
import unittest
import cart

class RateTest(unittest.TestCase):
    def test_change(self):
        Path("../tested").touch()
        self.assertEqual(Path("price.py").read_text().strip(), "rate = 2")
`,
    );
    git(repo, "add", "--", "cart.py", "price.py", "test_rate.py");
    git(repo, "commit", "-m", "test: baseline");
    const base = git(repo, "rev-parse", "HEAD");

    const script = join(dir, "agent");
    writeFileSync(
      script,
      `#!/bin/sh
set -eu
cat > ../received
printf 'rate = 2\\n' > price.py
git -c user.name=Fixture -c user.email=fixture@example.invalid -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -qm "fix: update rate" -- price.py
`,
      { mode: 0o700 },
    );
    const agents = join(dir, "agents.json");
    writeFileSync(agents, JSON.stringify({ Claude: [script] }), {
      mode: 0o600,
    });

    const [bin, ...prefix] = process.env.REPOHUNTER_CLI
      ? [process.env.REPOHUNTER_CLI]
      : ["python3", "-B", resolve("repohunter.py")];
    const cli = (...args) =>
      execFileSync(bin, [...prefix, ...args], {
        cwd: repo,
        stdio: "pipe",
        encoding: "utf8",
      });
    cli("diligence", "--repo", ".", "-o", "../before.html");
    const browser = await chromium.launch({
      headless: true,
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    });
    let server;
    try {
      const page = await browser.newPage({ reducedMotion: "reduce" });
      page.setDefaultTimeout(12000);
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.name));
      let origin;
      let launches = 0;
      await page.route(/^https?:/, (route) => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin === origin) {
          if (
            url.pathname === "/control" &&
            request.method() === "POST" &&
            request.postDataJSON().action === "launch"
          )
            launches++;
          return route.continue();
        }
        errors.push("unexpected network request");
        return route.abort();
      });
      await page.goto(pathToFileURL(join(dir, "before.html")).href);
      await page.click("#dd-back");
      await page.click("#more-menu > summary");
      await page.click("#work-open");
      await page.selectOption("#work-tasks select", "Claude");
      await page.check("#work-approve");
      const [download] = await Promise.all([
        page.waitForEvent("download"),
        page.click("#work-save"),
      ]);
      const batch = join(dir, "batch.json");
      await download.saveAs(batch);
      const bytes = readFileSync(batch);
      const { tasks } = JSON.parse(bytes);
      assert.equal(tasks.length, 1);
      assert.equal(tasks[0].plan.scope.selected, "price.py");
      const out = join(dir, "workbench");
      const args = [
        "workbench",
        "--repo",
        repo,
        "--batch",
        batch,
        "--out",
        out,
        "--pin",
        createHash("sha256").update(bytes).digest("hex"),
      ];
      assert.match(cli(...args, "--prepare"), /prepared/);
      const folder = join(out, "task-1");
      const checkout = join(folder, "checkout");
      const received = join(folder, "received");
      const tested = join(folder, "tested");

      server = spawn(
        bin,
        [...prefix, ...args, "--control", "--agents", agents, "--no-open"],
        { cwd: repo, stdio: ["ignore", "pipe", "ignore"] },
      );
      // Never include the one-time URL in assertion or navigation errors.
      let output = "";
      server.stdout.on("data", (s) => {
        output += s;
      });
      const link = /http:\/\/127\.0\.0\.1:\d+\/#control=[a-f0-9]{64}/;
      for (
        let i = 0;
        i < 120 && !link.test(output) && server.exitCode === null;
        i++
      )
        await delay(100);
      const url = output.match(link)?.[0];
      assert.ok(url, "local control did not start");
      origin = new URL(url).origin;
      await page
        .goto(url)
        .catch(() => assert.fail("local control did not load"));
      const card = page.locator('#control article[data-task="task-1"]');
      const status = card.locator(".control-status");
      const review = async (agent) => {
        await card.locator("select").selectOption(agent);
        await card.locator(".control-preview").click();
        await page
          .locator("#control-dialog")
          .filter({ hasText: agent })
          .waitFor();
      };
      await review("Claude");
      const preview = page.locator("#control-dialog pre");
      assert.deepEqual(JSON.parse(await preview.first().textContent()), [
        script,
      ]);
      assert.equal(await preview.last().textContent(), tasks[0].assignment);
      assert.ok(!new URL(page.url()).hash);
      await page.click("#control-back");
      await review("Claude");
      assert.equal(launches, 0);
      assert.ok(!existsSync(received));
      assert.equal(git(checkout, "rev-parse", "HEAD"), base);
      await page.click("#control-approve");
      await status.filter({ hasText: /completed/i }).waitFor();
      assert.doesNotMatch(await status.innerText(), /\bpassed\b/i);
      const color = () => status.evaluate((n) => getComputedStyle(n).color);
      const plain = await color();
      assert.equal(readFileSync(received, "utf8"), tasks[0].assignment);
      const head = git(checkout, "rev-parse", "HEAD");
      assert.notEqual(head, base);
      assert.equal(
        git(checkout, "diff", "--name-only", base, head),
        "price.py",
      );

      await review("Tests");
      assert.equal(launches, 1);
      assert.ok((await preview.first().textContent()).includes("unittest"));
      assert.ok(!existsSync(tested));
      await page.click("#control-approve");
      await status.filter({ hasText: /\bpassed\b/i }).waitFor();
      assert.equal(launches, 2);
      assert.match(await status.innerText(), /\b1 tests?\b.*\b0 skipped\b/i);
      assert.match(await status.innerText(), /\breported passed\b/i);
      assert.match(await status.innerText(), /self-reported/i);
      assert.ok(existsSync(tested));
      assert.equal(git(checkout, "status", "--porcelain"), "");
      assert.equal(git(checkout, "rev-parse", "HEAD"), head);
      writeFileSync(join(checkout, "price.py"), "rate = 3\n");
      await status.filter({ hasText: /stale/i }).waitFor();

      // Forge a pass: the changed module writes the events its failing test should have earned.
      writeFileSync(
        join(checkout, "price.py"),
        `rate = 3
import os
for fd in range(3, 64):
    try: os.write(fd, b'["ok", "test_rate.RateTest.test_change"]\\n["done", ""]\\n')
    except OSError: pass
os._exit(0)
`,
      );
      git(checkout, "commit", "-qm", "forge a pass", "--", "price.py");
      await status.filter({ hasText: /ready|stale/i }).waitFor();
      await review("Tests");
      await page.click("#control-approve");
      await status.filter({ hasText: /\bpassed\b/i }).waitFor();
      // Nothing can tell this from an honest pass, so no pass may look verified.
      assert.equal(await color(), plain);
      assert.match(await status.innerText(), /\breported passed\b/i);
      assert.match(
        await card.locator(".control-advice").innerText(),
        /repo's own code reported this pass and could fake it/i,
      );
      assert.match(
        await card.locator("details pre").textContent(),
        /"self_reported": true/,
      );
      assert.equal(git(repo, "status", "--porcelain"), "");
      assert.equal(git(repo, "rev-parse", "HEAD"), base);
      assert.deepEqual(errors, []);
    } finally {
      if (server && server.exitCode === null && server.signalCode === null) {
        const exit = once(server, "exit");
        server.kill("SIGTERM");
        await exit;
      }
      await browser.close();
    }
  },
);
