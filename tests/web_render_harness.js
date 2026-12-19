// Renders web/app.js in Node with a tiny DOM stand-in and canned API answers, then prints every
// HTML string the page assigned to innerHTML. Used by tests/test_security_web.py.
//   node web_render_harness.js <web dir> <payload.json> <location hash> [kk|ru|en]
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const [webDir, payloadPath, hash, lang = "en"] = process.argv.slice(2);
const payload = JSON.parse(fs.readFileSync(payloadPath, "utf8"));
const html = [];

function makeEl(id) {
  let inner = "";
  return {
    id, hidden: false, clientWidth: 800, textContent: "", className: "", dataset: {}, style: {}, value: "",
    classList: { add() {}, remove() {} },
    get innerHTML() { return inner; },
    set innerHTML(v) { inner = String(v); html.push(inner); },
    addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; },
    focus() {}, scrollIntoView() {}, setAttribute() {}, closest() { return null; },
  };
}
const els = new Map();
const byId = (id) => { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); };

globalThis.window = globalThis;
globalThis.document = {
  title: "", documentElement: { lang: "" }, hidden: false,
  getElementById: byId, addEventListener() {},
  querySelector: (sel) => byId(sel),
  querySelectorAll: () => [],
  createElement: () => makeEl("x"), body: { append() {} },
};
Object.defineProperty(globalThis, "navigator", { value: { language: "en", clipboard: {} }, configurable: true });
globalThis.localStorage = { getItem: () => lang, setItem() {} };
globalThis.location = { hash };
globalThis.addEventListener = () => {};
globalThis.setInterval = () => 0;
globalThis.scrollTo = () => {};
globalThis.matchMedia = () => ({ matches: true });
globalThis.fetch = async (url, opts) => {
  const key = Object.keys(payload).find((k) => url === k || url.startsWith(k + "?"));
  const body = key ? payload[key] : { detail: "missing" };
  return { ok: !!key, status: key ? 200 : 404, json: async () => body, blob: async () => ({}),
           arrayBuffer: async () => new TextEncoder().encode(JSON.stringify(body)).buffer };
};
globalThis.URL.createObjectURL = () => "blob:stub";

for (const f of ["i18n.js", "votekey.js", "compare.js", "mine.js", "app.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(webDir, f), "utf8"), { filename: f });
}
setTimeout(() => process.stdout.write(JSON.stringify({ html, title: document.title })), 300);
