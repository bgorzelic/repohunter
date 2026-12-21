// Reads {cases:[{ecosystem,name,doc}]} on stdin, runs the worker's package guard over each with the
// given registry document (null = not found, "error" = lookup failed) and prints the results.
import { checkPackage, NotFound } from "../worker/mcp/src/guard.js";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const out = [];
for (const c of JSON.parse(raw).cases) {
  out.push(await checkPackage(c.ecosystem, c.name, async () => {
    if (c.doc === null) throw new NotFound(c.name);
    if (c.doc === "error") throw new Error("boom");
    return c.doc;
  }));
}
process.stdout.write(JSON.stringify(out));
