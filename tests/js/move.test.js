// When the web-page app offers the native one.
import { test } from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const { checkMove, closeUpdate } = load(["checkMove", "closeUpdate"]);

function page(answer) {
  const button = { hidden: true };
  const shown = [], asked = [];
  globalThis.document = { getElementById: (id) => (id === "moveBtn" ? button : null) };
  globalThis.fetch = (url, opts) => {
    asked.push([url, opts && opts.method]);
    return Promise.resolve({ json: () => Promise.resolve(answer) });
  };
  globalThis.showMoveOffer = (data) => shown.push(data.version);
  globalThis.closeOverlay = () => {};
  return { button, shown, asked };
}

test("a Mac that can run it is offered the move, and Settings shows the button", async () => {
  const p = page({ offer: true, deferred: false, version: "3.0" });
  await checkMove(false);
  assert.deepEqual(p.shown, ["3.0"]);
  assert.equal(p.button.hidden, false);
});

test("put off today, it is offered only from Settings", async () => {
  const p = page({ offer: true, deferred: true, version: "3.0" });
  await checkMove(false);
  assert.deepEqual(p.shown, []);
  await checkMove(true);
  assert.deepEqual(p.shown, ["3.0"]);
});

test("any other Mac is offered nothing, and the button stays hidden", async () => {
  const p = page({ offer: false });
  await checkMove(false);
  await checkMove(true);
  assert.deepEqual(p.shown, []);
  assert.equal(p.button.hidden, true);
});

test("closing the offer puts it off for the day", () => {
  const p = page({});
  globalThis._moveOffered = true;
  globalThis._updateOffered = null;
  closeUpdate();
  assert.deepEqual(p.asked, [["/move/later", "POST"]]);
  assert.equal(globalThis._moveOffered, false);
});
