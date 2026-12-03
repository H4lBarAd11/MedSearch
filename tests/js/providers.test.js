// The AI provider: Anthropic directly, or OpenRouter in front of it. The page
// shows the key field of the provider in use and names it where the AI panel
// says whose key is needed.
//
//     node --test tests/js/*.test.js      (or just run the pytest suite)
import { test } from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const fns = load(["renderAiProvider", "setAiProvider", "closeSettings", "_aiNeeds", "loadLocalModels", "escHtml"]);

// The page around it, faked: the provider toggle, the two key fields, the
// models, and the AI panel's words.
function fakePage() {
  const els = {};
  const buttons = [
    {dataset: {provider: "anthropic"}, classList: {toggle() {}}, setAttribute() {}},
    {dataset: {provider: "openrouter"}, classList: {toggle() {}}, setAttribute() {}},
  ];
  const doc = {
    getElementById: (id) => (els[id] ||= {id, hidden: false, textContent: ""}),
    querySelector: () => ({textContent: ""}),
    querySelectorAll: () => buttons,
  };
  globalThis.document = doc;
  return {els, buttons};
}

function setup(provider) {
  const page = fakePage();
  globalThis.MS = {aiProvider: provider};
  globalThis.AI_PROVIDERS = {anthropic: {label: "Anthropic"}, openrouter: {label: "OpenRouter"},
                             local: {label: "Local model"}};
  globalThis._localAsked = 0;
  globalThis.localModel = "";
  globalThis.fetch = async () => ({json: async () => ({ok: true, models: []})});
  globalThis.aiProvider = provider;
  return page;
}

test("the provider in use is the one that came from the server", () => {
  setup("openrouter");
  fns.renderAiProvider();
  assert.equal(globalThis.aiProvider, "openrouter");
});

test("only the key field of the provider in use is shown", () => {
  const {els} = setup("anthropic");
  fns.renderAiProvider();
  assert.equal(els.anthropicKeyField.hidden, false);
  assert.equal(els.openrouterKeyField.hidden, true);
  assert.equal(els.openrouterModelField.hidden, true);
});

test("picking OpenRouter shows its key and its models", () => {
  const {els} = setup("anthropic");
  fns.setAiProvider("openrouter");
  assert.equal(globalThis.aiProvider, "openrouter");
  assert.equal(els.anthropicKeyField.hidden, true);
  assert.equal(els.openrouterKeyField.hidden, false);
  assert.equal(els.openrouterModelField.hidden, false);
});

test("a provider nobody knows is ignored", () => {
  setup("anthropic");
  fns.setAiProvider("not-a-provider");
  assert.equal(globalThis.aiProvider, "anthropic");
});

test("the AI panel says whose key it needs", () => {
  const {els} = setup("anthropic");
  fns.renderAiProvider();
  assert.match(els.aiKeyHint.textContent, /Anthropic/);
  fns.setAiProvider("openrouter");
  assert.match(els.aiKeyHint.textContent, /OpenRouter/);
});

test("leaving Settings without saving puts the old provider back", () => {
  setup("anthropic");
  globalThis._settingsSaved = false;
  globalThis._librariesBefore = null;
  globalThis._providerBefore = "anthropic";
  globalThis.renderProxyPicker = () => {};
  globalThis.closeOverlay = () => {};
  fns.setAiProvider("openrouter");
  fns.closeSettings();
  assert.equal(globalThis.aiProvider, "anthropic");
});

test("a saved provider stays the one that was saved", () => {
  setup("anthropic");
  globalThis._settingsSaved = true;
  globalThis._librariesBefore = null;
  globalThis._providerBefore = "anthropic";
  globalThis.renderProxyPicker = () => {};
  globalThis.closeOverlay = () => {};
  fns.setAiProvider("openrouter");
  fns.closeSettings();
  assert.equal(globalThis.aiProvider, "openrouter");
});

test("picking Local shows the server and the model, and no key", () => {
  const {els} = setup("anthropic");
  fns.setAiProvider("local");
  assert.equal(els.localAiField.hidden, false);
  assert.equal(els.localModelField.hidden, false);
  assert.equal(els.anthropicKeyField.hidden, true);
  assert.equal(els.openrouterKeyField.hidden, true);
  assert.match(els.aiKeyHint.textContent, /local model/);
});

// The list of models, as the server answers.
async function listed(answer, saved) {
  const {els} = setup("local");
  globalThis.localModel = saved;
  globalThis.fetch = async () => ({json: async () => answer});
  for (const id of ["set_local_model", "set_local_url"]) els[id] = {id, value: ""};
  await fns.loadLocalModels();
  return els;
}

test("the models are listed, and the online ones say so", async () => {
  const els = await listed({ok: true, models: [{name: "a<b", online: false}, {name: "c", online: true}]}, "c");
  assert.match(els.set_local_model.innerHTML, /a&lt;b/);
  assert.match(els.set_local_model.innerHTML, /c \(online\)/);
  assert.equal(els.set_local_model.value, "c");
});

test("the saved model stays listed while its server is off", async () => {
  const els = await listed({ok: false, message: "No local model answers"}, "mine");
  assert.match(els.set_local_model.innerHTML, /value="mine"/);
  assert.equal(els.localModelState.textContent, "No local model answers");
});

test("a server with no model says what to do", async () => {
  const els = await listed({ok: true, models: []}, "");
  assert.match(els.localModelState.textContent, /Download one/);
});
