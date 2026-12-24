// Run from the project root with REPOHUNTER_PLAYWRIGHT and optionally CHROME.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { execFileSync } from "node:child_process";
const library = process.env.REPOHUNTER_PLAYWRIGHT;
test(
  "offline approval, scoped handoff, rescan and private receipt",
  { skip: !library },
  async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const dir = mkdtempSync(
      join(process.env.REPOHUNTER_CYCLE_DIR || tmpdir(), "cycle-"),
    );
    const repo = join(dir, "checkout-demo");
    mkdirSync(repo);
    const run = (bin, ...args) =>
      execFileSync(bin, args, { cwd: repo, stdio: "pipe", encoding: "utf8" });
    const git = (...args) =>
      run(
        "git",
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "commit.gpgsign=false",
        ...args,
      ).trim();
    const cli = (...args) =>
      process.env.REPOHUNTER_CLI
        ? run(process.env.REPOHUNTER_CLI, ...args)
        : run("python3", "-B", resolve("repohunter.py"), ...args);
    const pricing = (op) =>
      writeFileSync(
        join(repo, "pricing.py"),
        "def discount(total):\n    return 10 if total " + op + " 100 else 0\n",
      );
    git("init", "-b", "main");
    pricing(">");
    writeFileSync(
      join(repo, "checkout.py"),
      "from pricing import discount\ndef due(total):\n    return total - discount(total)\n",
    );
    writeFileSync(
      join(repo, "test_checkout.py"),
      "import checkout\nassert checkout.due(100) == 90\n",
    );
    git("add", "--", "pricing.py", "checkout.py", "test_checkout.py");
    git("commit", "-m", "test: reproduce boundary error");
    const base = git("rev-parse", "HEAD");
    assert.throws(
      () => run("python3", "-B", "test_checkout.py"),
      /AssertionError/,
    );
    cli("diligence", "--repo", ".", "-o", join(dir, "before.html"));
    const browser = await chromium.launch({
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      headless: true,
    });
    try {
      const page = await browser.newPage({ reducedMotion: "reduce" });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.route(/^https?:/, (r) => {
        errors.push("unexpected network");
        return r.abort();
      });
      page.setDefaultTimeout(4000);
      const el = (s) => page.locator(s);
      const save = async (s) => {
        const [d] = await Promise.all([
          page.waitForEvent("download"),
          page.click(s),
        ]);
        const file = join(dir, d.suggestedFilename());
        await d.saveAs(file);
        return file;
      };
      console.log("Fixture", dir);
      await page.goto(pathToFileURL(join(dir, "before.html")).href);
      await page.click("#dd-back");
      await page.click("#more-menu > summary");
      await page.click("#review-open");
      await page.fill("#review-filter", "pricing.py");
      await page.click("#suggestions button");
      assert.match(
        await el("#review-impact").innerText(),
        /test_checkout[.]py → checkout[.]py → pricing[.]py/,
      );
      await el("#cycle-plan summary").press("Enter");
      assert.equal(await el("#cycle-paths").innerText(), "pricing.py");
      assert.ok(await el("#cycle-save").isDisabled());
      await page.check("#cycle-approve");
      const file = await save("#cycle-save");
      const pin = createHash("sha256").update(readFileSync(file)).digest("hex");
      assert.ok((await el("#cycle-command").innerText()).includes(pin));
      await page.click("#task-open");
      assert.match(
        readFileSync(await save("#task-save"), "utf8"),
        /pricing\.py/,
      );
      const recheck = () =>
        cli(
          "recheck",
          "--repo",
          ".",
          "--plan",
          file,
          "--pin",
          pin,
          "-o",
          join(dir, "after.html"),
        );
      assert.throws(recheck, /Cannot recheck/);
      pricing(">=");
      git(
        "commit",
        "-m",
        "fix: apply discount at the boundary",
        "--",
        "pricing.py",
      );
      run("python3", "-B", "test_checkout.py");
      assert.match(recheck(), /unverified/);
      await page.goto(pathToFileURL(join(dir, "after.html")).href);
      await el("#cycle-result").waitFor();
      const map = JSON.parse(await el("#embedded-map").textContent());
      assert.equal(map.recheck.head, git("rev-parse", "HEAD"));
      assert.equal(map.recheck.base, base);
      assert.equal(map.recheck.pin, pin);
      assert.equal(
        await el("#cycle-changed").innerText(),
        "1 changed file within scope",
      );
      assert.match(await el("#cycle-signal").innerText(), /still observed/);
      assert.equal(await el("#cycle-test").innerText(), "Tests unverified");
      await page.click("#cycle-result summary");
      await page.selectOption("#cycle-behavior", "passed");
      assert.ok(await el("#cycle-export").isDisabled());
      await page.fill("#cycle-ref", "test_checkout.py");
      const receipt = JSON.parse(
        readFileSync(await save("#cycle-export"), "utf8"),
      );
      assert.equal(receipt.head, map.recheck.head);
      assert.equal(receipt.example, false);
      assert.equal(receipt.executed_by_repohunter, false);
      assert.equal(receipt.reviewer_result, "passed");
      assert.equal(receipt.reference, "test_checkout.py");
      await page.click("#cycle-map");
      assert.equal(await el("#lens").inputValue(), "blast");
      assert.deepEqual(errors, []);
      writeFileSync(join(dir, "demo-map.json"), JSON.stringify(map) + "\n");
    } finally {
      await browser.close();
    }
  },
);
