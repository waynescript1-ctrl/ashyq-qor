// Drives the "AI report" page (#/ai in web/app.js) in Node with a tiny DOM stand-in: renders it, submits the
// order form, runs the status polls and prints every HTML string and status text the page produced, plus the
// requests it sent. Used by tests/test_paid_report_web.py.
//   node ai_page_harness.js <web dir> <payload.json> [kk|ru|en]
// payload: {"<url>": answer | {"__seq": [answer, ...]}} (a sequence answers one call each, the last one repeats);
// an answer {"__status": 429, "detail": "..."} is an HTTP error. payload.__steps: ["submit", "poll", "simulate", ...]
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const [webDir, payloadPath, lang = "en"] = process.argv.slice(2);
const payload = JSON.parse(fs.readFileSync(payloadPath, "utf8"));
const html = [];
const texts = [];
const sent = [];
const handlers = {};
const timers = [];

function makeEl(id) {
  let inner = "";
  let text = "";
  return {
    id, hidden: false, clientWidth: 800, className: "", dataset: {}, style: {}, value: "", disabled: false,
    get textContent() { return text; },
    set textContent(v) { text = String(v); texts.push(text); },
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    get innerHTML() { return inner; },
    set innerHTML(v) { inner = String(v); html.push(inner); },
    addEventListener(type, fn) { (handlers[`${id}:${type}`] ||= []).push(fn); },
    querySelector() { return null; }, querySelectorAll() { return []; },
    focus() {}, scrollIntoView() {}, setAttribute() {}, getAttribute() { return null; }, closest() { return null; },
    insertAdjacentHTML(_w, v) { html.push(String(v)); },
  };
}
const els = new Map();
const byId = (id) => { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); };

globalThis.window = globalThis;
globalThis.document = {
  title: "", documentElement: { lang: "", getAttribute: () => "dark", setAttribute() {} }, hidden: false,
  getElementById: byId, addEventListener() {},
  querySelector: (sel) => byId(sel),
  querySelectorAll: () => [],
  createElement: () => makeEl("x"), body: { append() {} },
};
Object.defineProperty(globalThis, "navigator", { value: { language: "en", clipboard: {}, onLine: true }, configurable: true });
globalThis.localStorage = { getItem: () => lang, setItem() {} };
globalThis.location = { hash: "#/ai", replace() {} };
globalThis.addEventListener = () => {};
globalThis.setInterval = (fn) => { timers.push(fn); return timers.length; };
globalThis.clearInterval = (n) => { if (n) timers[n - 1] = null; };
globalThis.scrollTo = () => {};
globalThis.matchMedia = () => ({ matches: true });
globalThis.fetch = async (url, opts = {}) => {
  sent.push({ url, method: opts.method || "GET", body: opts.body || null });
  const key = Object.keys(payload).find((k) => url === k || url.startsWith(k + "?"));
  let body = key ? payload[key] : { __status: 404, detail: "missing" };
  if (body && Array.isArray(body.__seq)) body = body.__seq.length > 1 ? body.__seq.shift() : body.__seq[0];
  const status = body && body.__status ? body.__status : 200;
  return { ok: status < 400, status, json: async () => body, blob: async () => ({}),
           arrayBuffer: async () => new TextEncoder().encode(JSON.stringify(body)).buffer };
};
globalThis.URL.createObjectURL = () => "blob:stub";

for (const f of ["i18n.js", "votekey.js", "compare.js", "mine.js", "app.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(webDir, f), "utf8"), { filename: f });
}

const tick = () => new Promise((r) => setTimeout(r, 30));
const form = {
  id: "ai-form",
  querySelector(sel) {
    if (sel === "#ai-camp") return { value: payload.__campaign || "auyl-mektep" };
    if (sel === "input[name=ai-lang]:checked") return { value: payload.__lang || "ru" };
    return byId(sel);
  },
};
async function run() {
  await tick();
  const base = timers.length;  // the page's own refreshers (health, map, ledger) are not the report poll
  for (const step of payload.__steps || []) {
    if (step === "submit") for (const fn of handlers["main:submit"] || []) fn({ target: form, preventDefault() {} });
    if (step === "poll") for (const fn of timers.slice(base).filter(Boolean)) await fn();
    if (step === "simulate") {
      const btn = byId("ai-sim"); btn.id = "ai-sim";
      for (const fn of handlers["main:click"] || []) await fn({ target: btn, preventDefault() {} });
    }
    await tick();
  }
  process.stdout.write(JSON.stringify({ html, texts, sent, title: document.title,
                                        polling: timers.slice(base).some(Boolean) }));
}
run();
