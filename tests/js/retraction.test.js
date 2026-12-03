// A card already shown is marked when a later source says its paper was retracted.
import { test } from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { patchRetraction } = load(["retractionNote", "patchRetraction"]);

test("the card gets the note once, first, and its class", () => {
  const classes = new Set(), html = [];
  let removed = 0;
  const card = {
    classList: {toggle: (c, on) => on ? classes.add(c) : classes.delete(c)},
    querySelector: () => html.length ? {remove: () => { removed++; html.pop(); }} : null,
    insertAdjacentHTML: (where, h) => { assert.equal(where, "afterbegin"); html.push(h); },
  };
  globalThis.allArticles = [{title: "x"}];
  globalThis.document = {getElementById: id => id === "card_0" ? card : null};
  patchRetraction(0, "concern");
  assert.ok(html[0].includes("Expression of concern") && !classes.has("is-retracted"));
  patchRetraction(0, "retracted");
  assert.equal(html.length, 1);
  assert.ok(html[0].includes("Retracted.") && classes.has("is-retracted") && removed === 1);
  assert.equal(allArticles[0].retraction, "retracted");
});
