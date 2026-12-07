import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
const url = process.env.REPOHUNTER_TEST_URL,
  library = process.env.REPOHUNTER_PLAYWRIGHT;
test(
  "Spooky lenses, inspector and scope export stay honest and local",
  { skip: !url || !library },
  async () => {
    assert.equal(new URL(url).hostname, "127.0.0.1");
    const { chromium } = await import(pathToFileURL(resolve(library)).href);
    const browser = await chromium.launch({
      headless: true,
      executablePath:
        process.env.CHROME ||
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    });
    try {
      const page = await browser.newPage({
        viewport: { width: 1440, height: 1100 },
      });
      await page.route("**/*", (r) =>
        new URL(r.request().url()).origin === new URL(url).origin
          ? r.continue()
          : r.abort(),
      );
      await page.goto(url);
      await page
        .context()
        .grantPermissions(["clipboard-read", "clipboard-write"], {
          origin: new URL(url).origin,
        });
      await page.waitForFunction(
        () => document.querySelector("#detail h2")?.textContent === "index.ts",
      );
      assert.ok(
        await page.locator("#gap-summary").isVisible(),
        "inspect gaps control must be visible",
      );
      await page.locator("#gap-summary").click();
      assert.ok(
        await page
          .locator("#gap-list")
          .innerText()
          .then((t) => t.includes("outside-public-text-scope")),
      );
      await page.locator("#gap-summary").click();
      assert.equal(await page.locator("#lens option").count(), 4);
      await page.locator("#search").fill("intelligence/src");
      assert.equal(await page.locator("#connections").inputValue(), "selected");
      const city = await page.evaluate(() => ({
        count: points.length,
        visible: graph.nodes.filter(visible).length,
        neighborhoods: districts.reduce(
          (sum, d) => sum + d.neighborhoods.length,
          0,
        ),
        unrelated: connectionVisible({
          source: "unrelated-a",
          target: "unrelated-b",
        }),
      }));
      assert.equal(city.count, city.visible);
      assert.ok(city.neighborhoods > 5);
      assert.equal(city.unrelated, false);
      await page.locator("#connections").selectOption("none");
      assert.equal(
        await page.locator("#map").getAttribute("data-connections"),
        "none",
      );
      await page.locator("#connections").selectOption("selected");
      const evidence = await page.request
        .get(url + "api/map.json")
        .then((r) => r.json());
      const target = evidence.nodes.find(
        (n) => n.id === "intelligence/src/chat-engine.ts",
      );
      assert.ok(
        target,
        "real intelligence file with direct test import required",
      );
      await page.locator("#search").fill(target.id);
      await page.locator(".file-row").filter({ hasText: target.id }).click();
      await page.locator("#search").fill("intelligence/src");
      assert.match(
        await page.locator("#detail").innerText(),
        /Direct test imports/,
      );
      const out = process.env.REPOHUNTER_SCREENSHOTS;
      if (out) await mkdir(out, { recursive: true });
      const paint = await page.evaluate(() => {
        const events = [];
        let endpoint = false;
        const original = {
          fill: ctx.fill,
          fillText: ctx.fillText,
          quadraticCurveTo: ctx.quadraticCurveTo,
          arc: ctx.arc,
        };
        ctx.arc = function (...args) {
          endpoint = true;
          return original.arc.apply(this, args);
        };
        ctx.fill = function (...args) {
          events.push({ kind: endpoint ? "endpoint" : "building" });
          endpoint = false;
          return original.fill.apply(this, args);
        };
        ctx.fillText = function (text, ...args) {
          events.push({ kind: "label", text });
          return original.fillText.call(this, text, ...args);
        };
        ctx.quadraticCurveTo = function (...args) {
          events.push({ kind: "arc" });
          return original.quadraticCurveTo.apply(this, args);
        };
        try {
          draw();
          return events;
        } finally {
          Object.assign(ctx, original);
        }
      });
      assert.ok(
        paint.some(
          (e) => e.kind === "label" && /routes|gateway|agent-core/.test(e.text),
        ),
        "visible folder labels required",
      );
      assert.ok(
        paint.filter((e) => e.kind === "label").length <= 15,
        "overview label budget must keep buildings readable",
      );
      assert.ok(
        paint.findIndex((e) => e.kind === "arc") >
          paint.findLastIndex((e) => e.kind === "building"),
        "focus arcs must overlay buildings",
      );
      assert.ok(
        paint.findIndex((e) => e.kind === "label") >
          paint.findLastIndex((e) => e.kind === "building"),
        "labels must overlay buildings",
      );
      await page.locator("#role").selectOption("engine");
      assert.match(
        await page.locator("#edge-count").innerText(),
        /\d+ selected neighbors outside filter/,
      );
      for (const mode of ["all", "none", "selected"]) {
        await page.locator("#connections").selectOption(mode);
        assert.match(
          await page.locator("#edge-count").innerText(),
          /\d+ selected neighbors outside filter/,
          "filter notice must not depend on connection mode: " + mode,
        );
      }
      await page.locator("#role").selectOption("all");
      await page.locator("#search").fill("zz-no-such-path");
      assert.match(
        await page.locator("#edge-count").innerText(),
        /selected file outside filter/,
      );
      await page.locator("#search").fill("intelligence/src");
      assert.doesNotMatch(
        await page.locator("#edge-count").innerText(),
        /outside filter/,
      );
      const shown = await page.evaluate(() => {
        const node = graph.nodes.find((n) => n.id === selected);
        const ctx = document.getElementById("map").getContext("2d");
        const original = ctx.fillText,
          texts = [];
        ctx.fillText = function (text) {
          texts.push(String(text));
          return original.apply(this, arguments);
        };
        zoom = 2.8;
        draw();
        const p = points.find((n) => n.id === selected);
        const anchor = project(p.x, p.h + 12, p.z);
        ctx.fillText = original;
        zoom = 1;
        draw();
        return {
          name: node.name,
          mocking: node.decisions.mocking_tests,
          direct: node.decisions.direct_tests,
          dynamic: node.decisions.dynamic_importers,
          hasMockEdges: graph.edges.some((e) => e.kind === "mock"),
          headings: [...document.querySelectorAll("#detail h3")].map(
            (h) => h.textContent,
          ),
          notes: [...document.querySelectorAll("#detail small")].map(
            (s) => s.textContent,
          ),
          anchorOnCanvas:
            anchor.x >= 0 &&
            anchor.x <= width &&
            anchor.y >= 0 &&
            anchor.y <= height,
          labelDrawn: texts.includes(node.name),
        };
      });
      assert.equal(
        shown.labelDrawn,
        shown.anchorOnCanvas,
        "selected label is drawn only while its anchor is on the canvas",
      );
      // Snapshots built before mock evidence existed have no mock edges: nothing to assert there.
      if (shown.hasMockEdges) {
        assert.ok(
          shown.headings.includes(
            "Tests that mock this file · " + shown.mocking.length,
          ),
          "mocking tests must be listed apart from direct tests",
        );
        assert.ok(
          shown.mocking.every((p) => !shown.direct.includes(p)),
          "a test that mocks the file is never its direct test",
        );
        if (shown.dynamic.length)
          assert.ok(shown.notes.some((t) => t.includes("dynamic import()")));
      }
      await page.locator(".workspace").scrollIntoViewIfNeeded();
      if (out)
        await page
          .locator(".workspace")
          .screenshot({ path: resolve(out, "city.png") });
      for (const mode of ["blast", "diff", "hotspots"]) {
        await page.locator("#lens").selectOption(mode);
        assert.equal(
          await page.locator("#map").getAttribute("data-lens"),
          mode,
        );
        assert.ok((await page.locator("#lens-status").innerText()).length > 20);
        if (out) await page.screenshot({ path: resolve(out, mode + ".png") });
      }
      await page.locator("#copy-scope").click();
      const scope = JSON.parse(
        await page.locator("#scope-output").inputValue(),
      );
      assert.deepEqual(
        JSON.parse(await page.evaluate(() => navigator.clipboard.readText())),
        scope,
      );
      assert.equal(scope.selected, target.id);
      assert.equal(scope.advisory_only, true);
      assert.deepEqual(
        scope.allowed_paths,
        [target.id, ...target.decisions.direct_tests].sort(),
      );
      assert.ok(
        !scope.allowed_paths.some(
          (p) =>
            target.decisions.importers.includes(p) &&
            !target.decisions.direct_tests.includes(p),
        ),
      );
      assert.equal(scope.suggested_test.cwd, "intelligence");
      assert.equal(scope.suggested_test.argv[0], "npm");
      assert.equal(scope.default_access, "forbidden");
      if (out)
        await writeFile(
          resolve(out, "scope.json"),
          JSON.stringify(scope, null, 2),
        );
      // Clipboard denied: retain an accessible visible manual-copy fallback.
      await page.evaluate(() =>
        Object.defineProperty(navigator, "clipboard", {
          configurable: true,
          value: {
            writeText: async () => {
              throw Error("denied");
            },
          },
        }),
      );
      await page.locator("#copy-scope").click();
      assert.match(
        await page.locator("#scope-status").innerText(),
        /manually/i,
      );
      assert.ok(await page.locator("#scope-output").isVisible());
      await page.locator("#copy-brief").click();
      assert.match(
        await page.locator("#scope-output").inputValue(),
        /worktree brief/,
      );
      await page.locator("#large-untested").check();
      assert.equal(
        await page.locator("#map").getAttribute("data-lens"),
        "large-untested",
      );
      assert.match(await page.locator("#lens-status").innerText(), /100 lines/);
      assert.ok(await page.locator("#lens").isDisabled());
      await page.locator("#large-untested").uncheck();
      if (out) await page.screenshot({ path: resolve(out, "scope.png") });
      await page.setViewportSize({ width: 390, height: 844 });
      await page.waitForFunction(
        () => !document.querySelector("#map-options").open,
      );
      const mobile = await page.evaluate(() => ({
        top:
          document.querySelector(".viewport").getBoundingClientRect().top +
          scrollY,
        controls: document
          .querySelector(".map-tools")
          .getBoundingClientRect()
          .toJSON(),
        caption: document
          .querySelector(".map-caption")
          .getBoundingClientRect()
          .toJSON(),
      }));
      assert.ok(
        mobile.top < 760,
        `map too far down: ${mobile.top}; ${JSON.stringify(await page.evaluate(() => ({ open: document.querySelector("#map-options").open, parts: [...document.querySelector("main").children].slice(0, 8).map((e) => ({ name: e.className || e.id, height: e.getBoundingClientRect().height })) })))}`,
      );
      assert.ok(
        mobile.controls.top >= mobile.caption.bottom,
        "zoom controls overlap caption",
      );
      assert.ok(mobile.controls.height >= 44);
      await page.locator("#map-options summary").click();
      assert.equal(
        await page.evaluate(() => document.documentElement.scrollWidth),
        390,
      );
      assert.ok(await page.locator("#lens").isVisible());
    } finally {
      await browser.close();
    }
  },
);
