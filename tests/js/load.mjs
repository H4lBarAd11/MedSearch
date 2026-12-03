// Evaluates named functions from the real app.js, which as a whole needs a browser to run.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const APP_JS = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "static", "js", "app.js");

/** Top-level functions only; counts every brace, so those in comments and strings must balance too. */
function extract(src, name) {
  const start = src.search(new RegExp(`^(?:async\\s+)?function ${name}\\s*\\(`, "m"));
  if (start < 0) throw new Error(`function ${name} not found in app.js`);
  let i = src.indexOf("{", start), depth = 0;
  for (let j = i; j < src.length; j++) {
    if (src[j] === "{") depth++;
    else if (src[j] === "}" && --depth === 0) return src.slice(start, j + 1);
  }
  throw new Error(`function ${name} is not balanced`);
}

export function load(names) {
  const src = readFileSync(APP_JS, "utf8");
  const body = names.map((n) => extract(src, n)).join("\n");
  // eslint-disable-next-line no-new-func
  return new Function(`${body}\nreturn {${names.join(",")}};`)();
}
