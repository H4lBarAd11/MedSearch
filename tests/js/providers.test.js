// The AI provider.
import { test } from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const fns = load(["renderAiProvider", "setAiProvider", "setLocalRuns", "_loadLocal", "closeSettings", "_aiNeeds",
                  "loadLocalModels", "loadBuiltin", "renderBuiltin", "escHtml", "escAttr", "_gb"]);

function fakePage() {
  const els = {};
  const buttons = [
    {dataset: {provider: "anthropic"}, classList: {toggle() {}}, setAttribute() {}},
    {dataset: {provider: "openrouter"}, classList: {toggle() {}}, setAttribute() {}},
  ];
  const doc = {
    getElementById: (id) => (els[id] ||= {id, hidden: false, textContent: "", children: [],
                                          classList: {contains: () => false, toggle() {}}}),
    querySelector: () => ({textContent: ""}),
    querySelectorAll: () => buttons,
  };
  globalThis.document = doc;
  return {els, buttons};
}

function setup(provider, available = false) {
  const page = fakePage();
  globalThis.localRuns = "medsearch";
  globalThis.builtinModel = "";
  globalThis.builtin = {available, models: []};
  globalThis._builtinTimer = null;
  globalThis.fail = (text) => { globalThis.failed = text; };
  globalThis.MS = {aiProvider: provider};
  globalThis.AI_PROVIDERS = {anthropic: {label: "Anthropic"}, openrouter: {label: "OpenRouter"},
                             local: {label: "Local model"}};
  globalThis._localAsked = 0;
  globalThis.localModel = "";
  globalThis.aiHasKey = false;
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

test("before AI is set up, the AI panel names every choice", () => {
  const {els} = setup("anthropic");
  fns.renderAiProvider();
  assert.match(els.aiKeyHint.textContent, /free local model.*Anthropic or OpenRouter/);
  fns.setAiProvider("local");
  assert.match(els.aiKeyHint.textContent, /local model/);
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

test("without a built-in runner, Local shows only the server", () => {
  const {els} = setup("local", false);
  fns.renderAiProvider();
  assert.equal(els.localRunsField.hidden, true);
  assert.equal(els.builtinField.hidden, true);
  assert.equal(els.localAiField.hidden, false);
});

test("with one, Local offers In MedSearch first, and Ollama on request", () => {
  const {els} = setup("local", true);
  fns.renderAiProvider();
  assert.equal(els.localRunsField.hidden, false);
  assert.equal(els.builtinField.hidden, false);
  assert.equal(els.localAiField.hidden, true);
  fns.setLocalRuns("server");
  assert.equal(els.builtinField.hidden, true);
  assert.equal(els.localAiField.hidden, false);
});

const MODELS = {available: true, recommended: "b", models: [
  {id: "a", name: "A<", size: 2.5e9, ram: 8, downloaded: true, download: null},
  {id: "b", name: "B", size: 5e9, ram: 16, downloaded: false, download: {state: "downloading", done: 3e9, total: 5e9}},
  {id: "c", name: "C", size: 9e9, ram: 32, downloaded: false, download: {state: "error", done: 1, total: 9e9, error: "It <stopped>"}}]};

test("the models show their size, progress and problems, and a downloaded one is picked", async () => {
  const {els} = setup("local", true);
  els.settingsOverlay = {classList: {contains: () => false}};
  globalThis.fetch = async () => ({json: async () => MODELS});
  await fns.loadBuiltin();
  const html = els.builtinList.innerHTML;
  assert.match(html, /A&lt;/);
  assert.match(html, /2\.5 GB · for 8 GB computers/);
  assert.match(html, /value="60"/);
  assert.match(html, /It &lt;stopped&gt;/);
  assert.match(html, />Go on</);
  assert.equal(globalThis.builtinModel, "a");
});

test("progress is asked for only while Settings is open", async () => {
  const {els} = setup("local", true);
  globalThis.fetch = async () => ({json: async () => MODELS});
  els.settingsOverlay = {classList: {contains: () => false}};
  await fns.loadBuiltin();
  assert.equal(globalThis._builtinTimer, null);
  els.settingsOverlay = {classList: {contains: (c) => c === "open"}};
  await fns.loadBuiltin();
  assert.notEqual(globalThis._builtinTimer, null);
  clearTimeout(globalThis._builtinTimer);
});

test("a download that is refused says why", async () => {
  setup("local", true).els.settingsOverlay = {classList: {contains: () => false}};
  globalThis.fetch = async () => ({json: async () => ({ok: false, message: "No room", ...MODELS})});
  await fns.loadBuiltin("download", "c");
  assert.equal(globalThis.failed, "No room");
});

async function listed(answer, saved) {
  const {els} = setup("local");
  globalThis.localModel = saved;
  globalThis.fetch = async () => ({json: async () => answer});
  for (const id of ["set_local_model", "set_local_url"]) els[id] = {id, value: ""};
  await fns.loadLocalModels();
  return els;
}

test("the models are listed", async () => {
  const els = await listed({ok: true, models: [{name: "a<b"}, {name: "c"}]}, "c");
  assert.match(els.set_local_model.innerHTML, /a&lt;b/);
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
