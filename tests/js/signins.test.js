// Must agree with signins.domain_of: both are checked against tests/signin_domains.json.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { load } from "./load.mjs";

const { signinDomain } = load(["signinDomain"]);
const CASES = JSON.parse(readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), "..", "signin_domains.json"), "utf8"));

test("Settings names the domain the sign-in is filled on", () => {
  for (const [url, domain] of CASES) assert.equal(signinDomain(url), domain, url);
});
