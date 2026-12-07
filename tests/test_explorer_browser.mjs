// Opt-in real Chromium smoke tests against a local SpookyJuice snapshot. No package installation.
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const url = process.env.REPOHUNTER_TEST_URL;
const library = process.env.REPOHUNTER_PLAYWRIGHT;
test(
  "Spooky TypeScript selection, source warnings, flat axes and mobile layout",
  { skip: !url || !library },
  async () => {
    assert.equal(new URL(url).hostname, "127.0.0.1", "loopback preview only");
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const browser = await chromium.launch({
      headless: true,
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      args: ["--disable-background-networking"],
    });
    try {
      const page = await browser.newPage({
        viewport: { width: 1440, height: 1000 },
      });
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      await page.route("**/*", (route) =>
        new URL(route.request().url()).origin === new URL(url).origin
          ? route.continue()
          : route.abort(),
      );
      await page.goto(url);
      await page.locator("#download").waitFor({ state: "visible" });
      await page.waitForFunction(
        () => document.querySelector("#detail h2")?.textContent === "index.ts",
      );
      assert.match(
        await page.locator("#scope-warning").innerText(),
        /Partial picture of the project/,
      );
      const positions = await page.evaluate(() => ({
        warning: document
          .querySelector("#scope-warning")
          .getBoundingClientRect().top,
        canvas: document.querySelector("#map").getBoundingClientRect().top,
      }));
      assert.ok(
        positions.warning < positions.canvas,
        "warning must precede map",
      );
      await page.locator("#search").fill("intelligence/src");
      assert.ok(
        (await page.locator(".file-row").count()) > 100,
        "actual intelligence code must be searchable",
      );
      assert.match(
        await page.locator("#detail").innerText(),
        /TypeScript \/ JavaScript AST/,
      );
      await page
        .getByRole("button", {
          name: "intelligence/src/chat-engine.ts",
          exact: true,
        })
        .click();
      assert.equal(
        await page.locator("#detail h2").innerText(),
        "chat-engine.ts",
      );
      assert.ok(
        await page.evaluate(
          () =>
            document.querySelector("#detail h2").getBoundingClientRect().top >=
            document.querySelector(".inspector").getBoundingClientRect().top,
        ),
        "new selection title must not remain above the inspector scroll",
      );
      await page.locator("#viewflat").click();
      const axes = await page.evaluate(() => ({
        a: project(0, 0, 0),
        x: project(50, 0, 0),
        z: project(0, 0, 50),
        high: project(0, 170, 0),
      }));
      assert.equal(axes.a.y, axes.x.y);
      assert.equal(axes.a.x, axes.z.x);
      assert.equal(axes.a.y, axes.high.y);
      await page.locator("#map").press("Home");
      const before = await page.locator("#map").screenshot();
      await page.locator("#map").press("ArrowRight");
      assert.deepEqual(
        await page.locator("#map").screenshot(),
        before,
        "flat keyboard orbit must not alter geometry",
      );
      const out = process.env.REPOHUNTER_SCREENSHOTS;
      if (out) {
        await mkdir(out, { recursive: true });
        await page.screenshot({ path: resolve(out, "playwright-flat.png") });
      }
      await page.locator("#view3d").click();
      if (out)
        await page.screenshot({ path: resolve(out, "playwright-3d.png") });
      await page.setViewportSize({ width: 390, height: 844 });
      assert.ok(await page.locator("#scope-warning").isVisible());
      assert.equal(
        await page.evaluate(() => document.documentElement.scrollWidth),
        390,
        "no horizontal mobile overflow",
      );
      if (out)
        await page.screenshot({ path: resolve(out, "playwright-mobile.png") });
      assert.deepEqual(errors, []);
    } finally {
      await browser.close();
    }
  },
);
