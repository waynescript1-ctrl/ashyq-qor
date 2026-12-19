/* Service worker of the installable page (docs/DEVICES.md). Registered by web/pwa.js on http(s) only.

   App shell (this folder's own files): cache first, refreshed in the background, so the page opens offline and
   the next visit gets the new files. Bump VERSION when the shell list changes; old caches are dropped on activate.

   /api/: network first. Only public GET reads that are the same for every visitor are kept (the allow-list
   below: ledgers, proposals, audit report, health). When the network fails, the last good copy is answered
   with the header X-AQ-Offline = the time it was fetched, and the page says "offline copy, as of <time>".
   Never cached: any write (POST), donor-code lookups and receipts, QR pictures (they carry a payment link),
   paid-report quotes and status, the ask box, anything with an unknown query parameter.
   The #/mine page sends nothing at all (web/mine.js), and a URL hash never reaches a worker. */
"use strict";

const VERSION = "aq-v1";
const SHELL = `${VERSION}-shell`;
const API = `${VERSION}-api`;
const CORE = [
  "./", "index.html", "style.css", "theme-init.js", "i18n.js", "votekey.js", "compare.js", "mine.js", "app.js",
  "pwa.js", "favicon.svg", "manifest.webmanifest", "icon-192.png", "icon-512.png", "icon-maskable-512.png",
  "apple-touch-icon.png", "fonts/golos-text.woff2", "fonts/literata.woff2", "knot.webp", "knot-light.webp",
];
// present only in some builds (the static snapshot) or loaded on demand: cached if they exist
const OPTIONAL = ["snapshot-data.js", "snapshot-shim.js", "verify.js", "sample-pack.json"];

const PUBLIC_API = [
  /^\/api\/(meta|health|campaigns|regions|proposals|zcg|path|report)$/,
  /^\/api\/campaigns\/[\w-]{1,64}(\/explain)?$/,
  /^\/api\/proposals\/\d{1,9}$/,
  /^\/api\/report\/(report\.csv|report\.json|SHA256SUMS)$/,
  /^\/api\/paid-reports\/(payback|books|offer|ledger|recorded)$/,
];
const PUBLIC_PARAMS = new Set(["lang", "campaign", "month"]);

function publicApi(url) {
  if (url.origin !== self.location.origin || !PUBLIC_API.some((re) => re.test(url.pathname))) return false;
  for (const k of url.searchParams.keys()) if (!PUBLIC_PARAMS.has(k)) return false;
  return true;
}

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const c = await caches.open(SHELL);
    await c.addAll(CORE);
    await Promise.all(OPTIONAL.map((f) => c.add(f).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    // no clients.claim(): a page starts under the worker from its next load, so a first visit is never
    // half served by the network and half by a worker that appeared midway
    for (const k of await caches.keys()) if (!k.startsWith(VERSION + "-")) await caches.delete(k);
  })());
});

async function shell(req, event, front) {
  const c = await caches.open(SHELL);
  const key = front ? "./" : req;  // the front page under any query string is one cached copy
  const hit = await c.match(key, { ignoreSearch: front });
  const fresh = fetch(req).then((r) => {
    if (r.ok && r.type === "basic") c.put(key, r.clone());
    return r;
  });
  if (hit) {
    event.waitUntil(fresh.catch(() => {}));
    return hit;
  }
  return fresh;
}

async function offlineCopy(c, req) {
  const hit = await c.match(req);
  if (!hit) return null;
  const h = new Headers(hit.headers);
  h.set("X-AQ-Offline", hit.headers.get("X-AQ-Fetched") || "");
  return new Response(await hit.arrayBuffer(), { status: hit.status, statusText: hit.statusText, headers: h });
}

async function api(req) {
  const c = await caches.open(API);
  let r;
  try {
    r = await fetch(req);
  } catch (err) {
    const copy = await offlineCopy(c, req);
    if (copy) return copy;
    throw err;
  }
  if (r.ok) {
    const h = new Headers(r.headers);
    h.set("X-AQ-Fetched", new Date().toISOString());
    await c.put(req, new Response(await r.clone().arrayBuffer(), { status: r.status, statusText: r.statusText, headers: h }));
    return r;
  }
  // the server or a proxy in front of it is down (502, 503, 504): the last good copy, labelled, beats an error
  return (r.status >= 500 && (await offlineCopy(c, req))) || r;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;  // writes go straight to the network, never stored
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const base = new URL(self.registration.scope).pathname;
  if (!url.pathname.startsWith(base)) return;
  if (url.pathname.includes("/api/")) {
    if (publicApi(url)) e.respondWith(api(req));
    return;  // everything else under /api/ passes through untouched
  }
  const front = req.mode === "navigate" && (url.pathname === base || url.pathname === base + "index.html");
  e.respondWith(shell(req, e, front));
});
