import test from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const library = process.env.REPOHUNTER_PLAYWRIGHT;

test(
  "public simulation runs offline with keyboard review, cancellation and map selection",
  { skip: !library },
  async () => {
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const browser = await chromium.launch({
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    });
    try {
      const page = await browser.newPage({
        viewport: { width: 375, height: 750 },
        reducedMotion: "reduce",
      });
      page.setDefaultTimeout(6500);
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.route("**/*", (route) => {
        const request = route.request();
        const { pathname } = new URL(request.url());
        if (request.method() !== "GET" || pathname === "/control") {
          errors.push("unexpected control request");
          return route.abort();
        }
        if (pathname.startsWith("/explorer/control."))
          return route.fulfill({
            path: "repohunter_explorer/static/" + pathname.split("/").pop(),
          });
        const path =
          "site" +
          (pathname === "/explorer/" ? "/explorer/index.html" : pathname);
        return existsSync(path) ? route.fulfill({ path }) : route.abort();
      });
      const base = "https://example.invalid/explorer/";
      await page.goto(base + "#control=" + "b".repeat(64));
      await page.waitForFunction(
        () => !document.querySelector("#work-open").disabled,
      );
      assert.equal(await page.locator("#control").count(), 0);
      await page.goto(base + "?workbench=demo");
      const card = page.locator("#control article").first();
      await page.getByText("Try a simulated run").press("Enter");
      assert.match(
        await page.locator("#control").innerText(),
        /Simulation only/,
      );
      const preview = card.locator(".control-preview");
      await preview.press("Enter");
      const dialog = page.locator("#control-dialog");
      assert.match(await dialog.innerText(), /Simulation only/);
      for (const node of [dialog, card]) {
        assert.ok(await node.evaluate((n) => n.scrollWidth <= n.clientWidth));
      }
      await page.keyboard.press("Escape");
      assert.equal(await dialog.isVisible(), false);
      // Overlapping previews must never switch the approval target.
      await page.locator(".control-preview").evaluateAll((buttons) => {
        buttons[0].click();
        buttons[1].click();
      });
      assert.match(await dialog.innerText(), /checkout\.py/);
      await page.keyboard.press("Escape");
      const status = card.locator(".control-status");
      assert.equal(await status.innerText(), "ready");
      await preview.press("Enter");
      await page.locator("#control-approve").press("Enter");
      await status.filter({ hasText: "running" }).waitFor();
      await card.locator(".control-cancel").press("Enter");
      await status.filter({ hasText: "cancelled" }).waitFor();
      await card.locator("select").selectOption("Tests");
      await preview.press("Enter");
      await page.locator("#control-approve").press("Enter");
      const other = page.locator("#control article").last().locator("select");
      await other.focus();
      await status.filter({ hasText: "reported passed" }).waitFor();
      assert.ok(await other.evaluate((n) => document.activeElement === n));
      await card.locator(".control-map").press("Enter");
      assert.ok(
        await page
          .locator("#map")
          .evaluate((n) => document.activeElement === n),
      );
      assert.deepEqual(errors, []);
    } finally {
      await browser.close();
    }
  },
);
