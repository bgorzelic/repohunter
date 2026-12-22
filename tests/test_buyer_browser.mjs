// Point REPOHUNTER_BUYER_REPORT at a disposable offline diligence report.
import test from "node:test";
import assert from "node:assert/strict";
import { tmpdir } from "node:os";
import { mkdtemp, readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const {
  REPOHUNTER_BUYER_REPORT: report,
  REPOHUNTER_PLAYWRIGHT: library,
  REPOHUNTER_SCREENSHOTS: out,
} = process.env;
for (const width of [1280, 375]) {
  test(
    "seller approval and offline file at " + width,
    { skip: !report || !library },
    async () => {
      const { chromium } = await import(pathToFileURL(resolve(library)));
      const browser = await chromium.launch({
        executablePath:
          process.env.CHROME ||
          "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        args: ["--disable-background-networking"],
      });
      try {
        const page = await browser.newPage({
          viewport: { width, height: 850 },
        });
        page.setDefaultTimeout(5000);
        const errors = [],
          remote = [],
          downloads = [];
        page.on("pageerror", (e) => errors.push(e.message));
        page.on("download", (d) => downloads.push(d));
        await page.route(/^https?:/, (r) => {
          remote.push(r.request().url());
          return r.abort();
        });
        await page.goto(pathToFileURL(resolve(report)).href);
        const at = (s) => page.locator(s);
        await at("#dd-brand").click();
        await at("#dd-by").fill("PRIVATE_MARKER<svg>");
        await at("#dd-apply").click();
        assert.match(await at("#dd-report").innerText(), /PRIVATE_MARKER/);
        const open = at("#dd-buyer"),
          approve = at("#buyer-approve"),
          save = at("#buyer-save");
        await open.focus();
        await page.keyboard.press("Enter");
        assert.ok((await approve.isDisabled()) && (await save.isDisabled()));
        await at("[data-section=size]").check();
        await approve.check();
        await page.keyboard.press("Escape");
        await at("#buyer-dialog").waitFor({ state: "hidden" });
        assert.equal(
          await page.evaluate(() => document.activeElement.id),
          "dd-buyer",
        );
        await open.click();
        assert.equal(await at("#buyer-dialog input:checked").count(), 0);
        await at("[data-section=tests]").check();
        await approve.check();
        assert.ok(await save.isEnabled());
        await at("[data-section=cycles]").check();
        assert.ok((await save.isDisabled()) && !(await approve.isChecked()));
        const paper = at("#buyer-preview article");
        assert.match(
          await paper.innerText(),
          /Withheld categories · Mapped files/,
        );
        assert.equal(
          await at("#buyer-dialog").evaluate(
            (d) => d.scrollWidth > d.clientWidth,
          ),
          false,
        );
        await page.emulateMedia({ media: "print" });
        assert.ok(await at("#dd-report").isHidden());
        await page.emulateMedia({ media: "screen" });
        if (out)
          await page.screenshot({
            path: resolve(out, "seller-" + width + ".png"),
          });
        await approve.check();
        const preview = await paper.evaluate((el) => el.outerHTML);
        assert.equal(downloads.length, 0);
        const [d] = await Promise.all([
          page.waitForEvent("download"),
          save.click(),
        ]);
        assert.equal(d.suggestedFilename(), "repohunter-buyer-brief.html");
        const bytes = await readFile(await d.path(), "utf8");
        assert.equal(bytes.split("<body>")[1].split("</body>")[0], preview);
        assert.doesNotMatch(
          bytes,
          /PRIVATE_MARKER|<script|<iframe|<form|<img|<link|href=|src=|https?:|\.py\b|[0-9a-f]{40}|embedded-map|agent_scopes/i,
        );
        assert.match(bytes, /default-src 'none'/);
        const dir = out || (await mkdtemp(resolve(tmpdir(), "buyer-")));
        const saved = resolve(
          dir,
          width === 1280 ? d.suggestedFilename() : "mobile-brief.html",
        );
        await d.saveAs(saved);
        await page.goto(pathToFileURL(saved).href);
        assert.equal(
          await at("article").evaluate((el) => el.outerHTML),
          preview,
        );
        assert.ok(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        );
        if (out)
          await page.screenshot({
            path: resolve(out, "buyer-" + width + ".png"),
            fullPage: true,
          });
        assert.deepEqual(errors, []);
        assert.deepEqual(remote, []);
      } finally {
        await browser.close();
      }
    },
  );
}
