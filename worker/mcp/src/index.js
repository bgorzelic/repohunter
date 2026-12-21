// Entry point. Kept to the one default export so nothing else is read as a Worker entrypoint.
import { handle } from "./app.js";

export default { fetch: (request, env) => handle(request, env) };
