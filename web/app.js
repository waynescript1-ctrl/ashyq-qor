/* Ashyq Qor public page. Vanilla JS, no build step. */
(() => {
  "use strict";

  const ZAT = 100_000_000;
  const LANGS = ["kk", "ru", "en"];
  const main = document.getElementById("main");

  const state = {
    lang: pickLang(),
    meta: { zec_kzt: null, network: "testnet" },
    list: null,
    camp: null,         // current campaign payload
    highlight: null,    // donor code to mark on the strip
    request: null,      // current payment request
    pollTimer: null,
    vote: null,         // {pid, stage: key|choose|pay, code, level, weight, result, error, busy}
    deleg: null,        // the "delegate my vote" helper: {typed, to, busy, error, result}
    regions: {},        // lang -> /api/regions answer (where help comes from)
    mapSeen: {},        // region code -> radius of its light as last shown, so a growing light grows smoothly
  };

  // ------------------------------------------------------------ text
  function pickLang() {
    const saved = localStorage.getItem("aq-lang");
    if (LANGS.includes(saved)) return saved;
    const nav = (navigator.language || "kk").slice(0, 2);
    return nav === "ru" ? "ru" : nav === "en" ? "en" : "kk";
  }
  const dict = () => window.I18N[state.lang];
  function t(key, vars) {
    // an unknown key (e.g. a status the page does not know yet) is shown as text, never as markup
    let s = dict()[key] ?? window.I18N.en[key] ?? esc(key);
    if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
    return s;
  }
  // "{n} donors" with a singular form where the language has one (key + "_1")
  const tn = (key, n) => t(n === 1 && dict()[`${key}_1`] ? `${key}_1` : key, { n: num(n) });
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const title = (c) => c[`title_${state.lang}`] || c.title_en;
  // yes = for, no = against; abstain only where the campaign's rule counts it (core/governance.py VoteRule)
  const choiceWord = (c) => t(c === "yes" ? "yes" : c === "abstain" ? "abstain" : "no");
  // payments that carry a governance memo (a vote, or a delegation of a vote): not donations in the lists
  const isGov = (tx) => tx.kind === "vote" || tx.kind === "deleg";

  // ------------------------------------------------------------ numbers
  function zec(zat, maxFrac = 4) {
    const v = zat / ZAT;
    const frac = v !== 0 && Math.abs(v) < 0.0001 ? 8 : maxFrac;
    return num(v, frac);
  }
  // Kazakhstan writes 1 234 567,5 for both Kazakh and Russian
  const numLocale = () => (state.lang === "en" ? "en-GB" : "ru-RU");
  const num = (v, frac = 0) => new Intl.NumberFormat(numLocale(), { maximumFractionDigits: frac }).format(v);
  const KK_MONTHS = ["қаң", "ақп", "нау", "сәу", "мам", "мау", "шіл", "там", "қыр", "қаз", "қар", "жел"];
  // ZEC to tenge: the operator's ZEC_KZT, else the rate stored in the repository with its date and source
  // (docs/runs/zec-kzt.rate.json, /api/meta kzt_rate); always approximate, never a price
  function datedRate() {
    const r = state.meta.kzt_rate;
    return r && typeof r.kzt_per_zec === "number" && r.kzt_per_zec > 0 && r.kzt_per_zec < 1e9
      && typeof r.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(r.date) ? r : null;
  }
  const kztRate = () => (state.meta.zec_kzt > 0 ? state.meta.zec_kzt : datedRate()?.kzt_per_zec || 0);
  function kzt(zat) {
    const r = kztRate();
    if (!r || !(zat > 0)) return "";
    const x = (zat / ZAT) * r;
    const v = x >= 1000 ? Math.round(x / 100) * 100 : Math.round(x);
    return t("kzt", { v: num(v) });
  }
  // " ≈ 31 300 ₸" next to an amount, or nothing without a rate
  const kz = (zat) => (kzt(zat) ? ` <span class="kzt">${kzt(zat)}</span>` : "");
  // the caption under the amounts: which rate, of which day, and that testnet coins have no value
  function kztNote() {
    const d = datedRate();
    const base = state.meta.zec_kzt > 0 ? t("kzt_rate", { r: num(state.meta.zec_kzt) })
      : d ? t("kzt_dated", { d: esc(d.date), r: num(d.kzt_per_zec), s: esc(String(d.source || "").slice(0, 200)) }) : "";
    return base && state.meta.network !== "mainnet" ? `${base} ${t("kzt_test")}` : base;
  }
  const toDate = (ts) => (typeof ts === "number" ? new Date(ts * 1000) : new Date(ts));
  function when(ts) {
    const d = toDate(ts);
    if (isNaN(d)) return "";
    if (state.lang === "kk") {
      const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
      return `${d.getDate()} ${KK_MONTHS[d.getMonth()]}, ${hm}`;
    }
    return new Intl.DateTimeFormat(dict().locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(d);
  }
  const mask = (code) => (code ? `${esc(String(code).slice(0, 4))}····` : "");
  const shortTx = (id) => { const s = String(id ?? ""); return `${esc(s.slice(0, 8))}…${esc(s.slice(-6))}`; };
  const conf = (n) => (n > 0 ? t("conf_n", { n: num(n) }) : t("pending"));
  // public block explorer (core/explorer.py, /api/meta explorer_tx); none on the demo chain
  function exLink(txid) {
    const tpl = state.meta.explorer_tx;
    if (typeof tpl !== "string" || !/^https:\/\/[^"<>\s]+$/.test(tpl) || !/^[0-9a-f]{64}$/.test(String(txid ?? ""))) return "";
    return ` <a class="ext" href="${esc(tpl.replace("{txid}", txid))}" target="_blank" rel="noopener noreferrer" title="${t("explorer_hint")}">${t("explorer")}<span aria-hidden="true"> ↗</span></a>`;
  }
  const VK = window.AQVoteKey;
  // target block spacing on Zcash since NU7 (ZIP 218); only used for the "≈ time left" hint
  const BLOCK_SECONDS = 25;
  function duration(blocks) {
    const min = Math.round((blocks * BLOCK_SECONDS) / 60);
    if (min < 60) return t("dur_m", { m: num(Math.max(min, 1)) });
    const h = Math.floor(min / 60);
    if (h < 48) return t("dur_hm", { h: num(h), m: num(min % 60) });
    return t("dur_d", { d: num(Math.round(h / 24)) });
  }
  const spendRef = (memo) => { const m = /^AQ1\|[^|]+\|OUT\|P(\d+)\|/.exec(memo || ""); return m ? +m[1] : null; };

  // ------------------------------------------------------------ api
  // web/sw.js answers a public read from its last good copy when the network is gone and says when it was fetched
  let offlineAt = null;
  function noteOffline(at) {
    offlineAt = at === null ? null : at || offlineAt || "";
    showOffline();
  }
  function showOffline() {
    const el = document.getElementById("offline-banner");
    if (!el) return;
    el.hidden = offlineAt === null;
    if (offlineAt !== null) el.textContent = t("offline_copy", { time: offlineAt && when(offlineAt) ? when(offlineAt) : "?" });
  }
  async function api(path, opts) {
    const r = await fetch(path, { credentials: "same-origin", referrerPolicy: "no-referrer", ...opts });
    if (!opts?.method || opts.method === "GET") noteOffline(r.headers?.get?.("X-AQ-Offline") ?? null);
    let bad = false;
    const body = await r.json().catch(() => { bad = true; return {}; });
    if (r.ok && bad) { const e = new Error("bad_response"); e.status = r.status; throw e; }  // a 200 that is not JSON (proxy page, captive portal) is a failed load, not data
    if (!r.ok) { const e = new Error(body.detail || r.status); e.status = r.status; e.detail = body.detail; throw e; }
    return body;
  }
  // donor codes and payment links travel in request bodies, never in URLs (logs, history, Referer)
  const postJson = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  // QR codes: <img data-qr="zcash:..."> gets its picture from POST /api/qr.svg as a blob: URL
  const qrUrls = [];
  function loadQrs(root) {
    (root || document).querySelectorAll("img[data-qr]").forEach(async (img) => {
      try {
        const r = await fetch("/api/qr.svg", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data: img.dataset.qr }) });
        if (!r.ok) return;
        const url = URL.createObjectURL(await r.blob());
        while (qrUrls.length > 8) URL.revokeObjectURL(qrUrls.shift());
        qrUrls.push(url);
        img.src = url;
      } catch { /* the link and the memo below the QR still work */ }
    });
  }
  // widths of tally bars are set through the CSSOM (no inline style attributes in markup: the CSP forbids them)
  function applyWidths(root) {
    (root || document).querySelectorAll("[data-w]").forEach((el) => { el.style.width = `${el.dataset.w}%`; });
  }

  // ------------------------------------------------------------ the woven strip
  // Donations are woven left to right as stripes on the top row, in arrival order.
  // What is not yet raised toward the goal stays as bare warp threads.
  // The bottom row is the fund's spending on the same scale.
  const IN_COLORS = ["var(--in-1)", "var(--in-2)", "var(--in-3)", "var(--in-4)", "var(--in-5)"];
  const OUT_COLORS = ["var(--out-1)", "var(--out-2)", "var(--out-3)"];

  function strip({ ins, outs, goal, width, mini = false, highlight = null }) {
    const W = Math.max(200, Math.floor(width));
    const raised = ins.reduce((a, x) => a + x.amount_zat, 0);
    const spent = outs.reduce((a, x) => a + x.amount_zat, 0);
    const scale = Math.max(goal || 0, raised, spent, 1);
    const px = (z) => (z / scale) * W;
    const topH = mini ? 22 : 76, gap = mini ? 3 : 18, botH = mini ? 9 : 34, pad = mini ? 0 : 14;
    const yTop = pad, yBot = pad + topH + gap, H = yBot + botH + (mini ? 0 : 6);
    const label = mini ? "" : ` aria-label="${esc(`${t("raised")} ${zec(raised)} ZEC, ${t("spent")} ${zec(spent)} ZEC, ${t("goal")} ${zec(goal || 0)} ZEC`)}"`;
    let s = `<svg class="strip${mini ? " mini" : ""}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-hidden="${mini}"${label}>`;

    // bare warp threads for the unraised part of the goal
    const rx = px(raised);
    if (rx < W - 1) {
      s += `<g class="warp">`;
      const step = mini ? 4 : 6;
      for (let x = Math.ceil(rx / step) * step + 1; x < W; x += step) s += `<line x1="${x}" y1="${yTop}" x2="${x}" y2="${yTop + topH}"/>`;
      s += `</g>`;
    }

    // donation stripes
    let x = 0;
    ins.forEach((tx, i) => {
      const w = Math.max(px(tx.amount_zat), mini ? 1.5 : 2.5);
      const hit = highlight && tx.donor_code === highlight;
      const fill = hit ? "var(--altyn)" : IN_COLORS[i % IN_COLORS.length];
      s += `<rect class="st${hit ? " hit" : ""}" data-tx="${esc(tx.txid)}" x="${x.toFixed(2)}" y="${yTop}" width="${Math.max(w - (mini ? 0.6 : 1.2), 1).toFixed(2)}" height="${topH}" fill="${fill}"/>`;
      if (hit && !mini) s += `<path class="hit-mark" d="M${(x + w / 2 - 7).toFixed(1)} 0 L${(x + w / 2 + 7).toFixed(1)} 0 L${(x + w / 2).toFixed(1)} ${pad - 3} Z"/>`;
      x += w;
    });

    if (!mini) {
      // ornament edge between the rows: small triangles along what has been raised
      const tw = 12, th = 7, ty = yTop + topH + (gap - th) / 2;
      s += `<g class="edge">`;
      for (let ex = 0; ex + tw <= Math.max(rx, tw); ex += tw) s += `<path d="M${ex} ${ty + th} L${ex + tw / 2} ${ty} L${ex + tw} ${ty + th} Z"/>`;
      s += `</g>`;
    }

    // spending stripes
    let ox = 0;
    outs.forEach((tx, i) => {
      const w = Math.max(px(tx.amount_zat), 2);
      s += `<rect class="st out" data-tx="${esc(tx.txid)}" x="${ox.toFixed(2)}" y="${yBot}" width="${Math.max(w - 1.2, 1).toFixed(2)}" height="${botH}" fill="${OUT_COLORS[i % OUT_COLORS.length]}"/>`;
      ox += w;
    });
    // what is still in the fund
    if (rx - ox > 1) s += `<rect class="left" x="${ox.toFixed(2)}" y="${yBot + 0.5}" width="${(rx - ox - 1).toFixed(2)}" height="${botH - 1}"/>`;

    // goal mark
    if (goal && !mini) {
      const gx = Math.min(px(goal), W - 1);
      s += `<line class="goal" x1="${gx}" y1="${yTop - 8}" x2="${gx}" y2="${yBot + botH + 4}"/>`;
    }
    return s + `</svg>`;
  }

  // ------------------------------------------------------------ pages
  function setTitle(s) { document.title = s ? `${s} | ${t("brand_full")}` : t("brand_full"); }

  // ------------------------------------------------------------ the front page's story
  // "You gave 5 000 ₸. Where did it go?" in five scenes, each built from the frozen records only: a donation of
  // the books, the weighed vote, the on-chain spend signed 2 of 3 with FROST, and a recount the page runs itself.
  const ST_DUR = [3200, 3600, 3600, 4000, 3600];  // ms per scene; the last scene (the buttons) stays
  const ST_ASK_KZT = 5000;
  async function storyData() {
    if (state.story?.data) return state.story.data;
    const list = state.list || [];
    const c = [...list].sort((a, b) => (b.donations || 0) - (a.donations || 0))[0];
    if (!c || !c.donations) return null;
    const slug = c.campaign.slug;
    const soft = (p) => api(p).catch(() => null);
    // /api/frost-spend and /api/path exist only in the static snapshot; the live server is not asked for them
    const frozen = !!(state.meta?.snapshot || state.meta?.replay);
    const [camp, props, frost, path, manifest] = await Promise.all([
      soft(`/api/campaigns/${encodeURIComponent(slug)}`), soft("/api/proposals"), (frozen ? soft("/api/frost-spend") : null),
      (frozen ? soft("/api/path") : null), soft("/api/report")]);
    const rate = kztRate();
    const gifts = (camp?.in || []).filter((x) => x.kind === "donation" && /^[0-9a-f]{64}$/.test(x.txid || ""));
    if (!gifts.length) return null;
    // the real donation nearest to the 5 000 ₸ of the question
    const gift = rate ? [...gifts].sort((a, b) => Math.abs(a.amount_zat / ZAT * rate - ST_ASK_KZT) - Math.abs(b.amount_zat / ZAT * rate - ST_ASK_KZT))[0]
      : [...gifts].sort((a, b) => a.amount_zat - b.amount_zat)[0];
    const prop = (props || []).find((p) => p.proposal.campaign_slug === slug && (p.yes_zat + p.no_zat) > 0) || null;
    // the recount: the report file is hashed here and its totals checked against the campaign list
    let recount = null;
    try {
      const r = await fetch("/api/report/report.json", { referrerPolicy: "no-referrer" });
      if (r.ok && manifest) {
        const buf = await r.arrayBuffer();
        const hash = await sha256Hex(buf);
        const doc = JSON.parse(new TextDecoder().decode(buf));
        const f = doc.closing?.fund || {};
        const sum = (k) => list.reduce((s, x) => s + (x[k] || 0), 0);
        const hashOk = hash === null ? null : hash === manifest.files["report.json"].sha256;
        const sumsOk = f.raised_zat - f.spent_zat === f.balance_zat && f.raised_zat === sum("raised_zat") && f.spent_zat === sum("spent_zat");
        recount = { in: f.raised_zat, out: f.spent_zat, left: f.balance_zat, hashOk, sumsOk,
                    verdict: !sumsOk || hashOk === false ? "fail" : hashOk ? "pass" : "nc" };
      }
    } catch { recount = null; }
    const okFrost = frost && /^[0-9a-f]{64}$/.test(frost.txid || "") && (frost.signers || []).length >= 2 ? frost : null;
    const testTpl = path?.explorer_tx?.test || state.meta.explorer_tx;
    const data = { slug, camp: c.campaign, gift, prop, frost: okFrost, recount, rate,
                   sales: (path?.mainnet_sales || []).length, testTpl };
    state.story = { ...(state.story || {}), data };
    return data;
  }
  const stTx = (tpl, txid) => {
    if (typeof tpl !== "string" || !/^https:\/\/[^"<>\s]+\{txid\}$/.test(tpl) || !/^[0-9a-f]{64}$/.test(String(txid ?? ""))) return `<code>${shortTx(txid)}</code>`;
    return `<a class="st-tx" href="${esc(tpl.replace("{txid}", txid))}" target="_blank" rel="noopener noreferrer"><code>${shortTx(txid)}</code> <span>CipherScan</span><span aria-hidden="true"> ↗</span></a>`;
  };
  function storyScene(i, d) {
    const z = (v) => `${zec(v)} ZEC`;
    if (i === 0) {
      const r = datedRate();
      return `<h2 class="st-h" id="st-h">${t("st_q", { v: num(ST_ASK_KZT) })}</h2>
        <p class="st-p">${d.rate ? t("st_q_sub", { z: zec(ST_ASK_KZT / d.rate * ZAT), r: num(d.rate), d: esc(r?.date || "") }) : t("st_q_sub0")}</p>`;
    }
    if (i === 1) {
      const g = d.gift;
      return `<h2 class="st-h">${t("st_1_h")}</h2>
        <div class="st-card st-ledger" role="group" aria-label="${t("st_1_lbl")}">
          <span class="st-amt">+${z(g.amount_zat)}${d.rate ? ` <small>${kzt(g.amount_zat)}</small>` : ""}</span>
          <span class="st-who"><span class="st-veil" aria-hidden="true"></span><span>${t("st_hidden")}</span></span>
          <span class="st-meta">${t("st_block", { b: num(g.block_height) })} · ${t("st_code", { c: mask(g.donor_code) })} · ${t("st_shielded")}</span>
          <span class="st-meta">${stTx(d.testTpl, g.txid)}</span>
        </div>
        <p class="st-p">${t("st_1_p", { camp: esc(title(d.camp)) })}</p>`;
    }
    if (i === 2) {
      const p = d.prop;
      if (!p) return `<h2 class="st-h">${t("st_2_h")}</h2>`;
      const tot = p.yes_zat + p.no_zat, yes = Math.round((p.yes_zat / tot) * 100);
      return `<h2 class="st-h">${t("st_2_h")}</h2>
        <div class="st-card st-vote" role="group" aria-label="${esc(title(p.proposal))}">
          <p class="st-prop">«${esc(title(p.proposal))}»</p>
          <div class="st-bar2" data-y="${yes}" aria-hidden="true"><i></i></div>
          <p class="st-meta"><span class="st-yes">${t("yes")} ${z(p.yes_zat)}</span> · <span>${t("no")} ${z(p.no_zat)}</span> · <b>${p.status === "approved" ? t("st_approved") : t("st_open")}</b></p>
        </div>
        <p class="st-p">${t("st_2_p")}</p>`;
    }
    if (i === 3) {
      const f = d.frost;
      const keys = [1, 2, 3].map((k) => `<span class="st-key${f && f.signers.includes(k) ? " on" : ""}">${k}</span>`).join("");
      return `<h2 class="st-h">${t("st_3_h")}</h2>
        <div class="st-card st-frost" role="group" aria-label="FROST 2/3">
          <div class="st-keys" aria-hidden="true">${keys}<span class="st-sig">σ</span></div>
          ${f ? `<p class="st-meta">${t("st_3_p", { a: num(f.signers[0]), b: num(f.signers[1]), h: num(f.mined_height) })}</p>
          <p class="st-meta">${stTx(d.testTpl, f.txid)}</p>` : ""}
        </div>
        <p class="st-p st-note">${t("st_3_note")}</p>`;
    }
    if (i === 4) {
      const r = d.recount;
      if (!r) return `<h2 class="st-h">${t("st_4_h")}</h2>`;
      return `<h2 class="st-h">${t("st_4_h")}</h2>
        <div class="st-card st-count" role="group" aria-label="${t("st_4_lbl")}">
          <p class="st-eq"><span>${zec(r.in)}</span> − <span>${zec(r.out)}</span> = <b>${zec(r.left)}</b> <small>ZEC</small></p>
          <p class="st-meta">${t("st_4_p")} ${r.hashOk ? "✓" : r.hashOk === false ? "✗" : "—"}</p>
          <p class="st-stamp st-${r.verdict}">${t(`st_${r.verdict}`)}</p>
        </div>`;
    }
    const sales = d.sales;
    return `<h2 class="st-h">${t("st_end_h")}</h2>
      <ul class="st-sum">
        <li>+${z(d.gift.amount_zat)} <span>${t("st_s1")}</span></li>
        ${d.prop ? `<li>${t("yes")} ${Math.round(d.prop.yes_zat / (d.prop.yes_zat + d.prop.no_zat) * 100)}% <span>${t("st_s2")}</span></li>` : ""}
        ${d.frost ? `<li>2/3 <span>FROST</span></li>` : ""}
        ${d.recount ? `<li class="st-${d.recount.verdict}">${t(`st_${d.recount.verdict}`)}</li>` : ""}
      </ul>
      <p class="st-cta">
        <a class="btn light" href="#/c/${esc(d.slug)}/donate">${t("st_donate")}</a>
        <a class="btn ghost" href="#/audit">${t("st_recount")}</a>
        <a class="btn ghost" href="#/ai">${t("st_ai")}${sales ? ` <small>${tn("st_sales", sales)}</small>` : ""}</a>
      </p>`;
  }
  const ST_N = ST_DUR.length + 1;
  function storyShell() {
    const dots = Array.from({ length: ST_N }, (_, i) =>
      `<button type="button" class="st-seg" data-st="${i}" aria-label="${t("st_step", { n: i + 1, t: ST_N })}"><i></i></button>`).join("");
    return `<section class="story" id="story" aria-labelledby="st-name">
      <p class="st-name" id="st-name"><svg viewBox="0 0 28 28" aria-hidden="true"><use href="#mark"/></svg> <b>Ashyq Qor</b> <span lang="kk">Ашық қор</span> <span class="st-tag">${t("st_tag")}</span></p>
      <div class="st-segs" role="group" aria-label="${t("st_label")}">${dots}</div>
      <div class="st-stage"><div class="st-scene" id="st-scene" aria-live="off"><p class="loading">…</p></div>
        <svg class="st-big" viewBox="0 0 200 200" aria-hidden="true"><g class="st-wheel"><circle cx="100" cy="100" r="88"/><path class="st-sp" data-k="0" d="M100 100 L188.0 100.0"/><path class="st-sp" data-k="1" d="M100 100 L162.2 162.2"/><path class="st-sp" data-k="2" d="M100 100 L100.0 188.0"/><path class="st-sp" data-k="3" d="M100 100 L37.8 162.2"/><path class="st-sp" data-k="4" d="M100 100 L12.0 100.0"/><path class="st-sp" data-k="5" d="M100 100 L37.8 37.8"/><path class="st-sp" data-k="6" d="M100 100 L100.0 12.0"/><path class="st-sp" data-k="7" d="M100 100 L162.2 37.8"/><circle class="st-hub" cx="100" cy="100" r="30"/></g></svg>
        <svg class="st-steppe" viewBox="0 0 600 90" preserveAspectRatio="none" aria-hidden="true">
          <path class="st-hz" d="M0 70 Q150 58 300 66 T600 62"/>
          <path class="st-road" d="M30 70 L570 64"/>
          ${[30, 165, 300, 435, 570].map((x, i) => `<g class="st-stn" data-s="${i}" transform="translate(${x - 9} ${i < 2 ? 59 : 55})"><use href="#mark" width="18" height="18"/></g>`).join("")}
          <circle class="st-coin" r="6" cx="30" cy="70"/>
        </svg>
      </div>
      <div class="st-ctl">
        <button type="button" class="st-b" data-st-do="prev">${t("st_prev")}</button>
        <button type="button" class="st-b" data-st-do="play" aria-pressed="false"></button>
        <button type="button" class="st-b" data-st-do="next">${t("st_next")}</button>
        <button type="button" class="st-b st-skip" data-st-do="skip">${t("st_skip")}</button>
      </div>
    </section>`;
  }
  async function startStory() {
    const box = document.getElementById("story");
    if (!box) return;
    const d = await storyData();
    if (!d || !document.body.contains(box)) { box.hidden = !d; return; }
    const st = state.story;
    if (st.i === undefined) { st.i = 0; st.playing = !calm.matches; }
    const scene = box.querySelector("#st-scene");
    const playBtn = box.querySelector('[data-st-do="play"]');
    clearTimeout(st.timer);
    const show = (i, announce) => {
      st.i = Math.max(0, Math.min(ST_N - 1, i));
      scene.innerHTML = storyScene(st.i, d);
      scene.setAttribute("aria-live", announce ? "polite" : "off");
      box.dataset.scene = st.i;
      scene.querySelectorAll("[data-y]").forEach((el) => el.style.setProperty("--y", `${Number(el.dataset.y)}%`));
      box.querySelectorAll(".st-seg").forEach((b, k) => {
        b.classList.toggle("done", k < st.i); b.classList.toggle("now", k === st.i);
        if (k === st.i) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
      });
      const x = [30, 165, 300, 435, 570, 570][st.i];
      const coin = box.querySelector(".st-coin"); coin.setAttribute("cx", x); coin.setAttribute("cy", st.i < 2 ? 68 : 64);
      box.querySelectorAll(".st-sp").forEach((el) => el.classList.toggle("lit", Number(el.dataset.k) < Math.round((st.i * 8) / (ST_N - 1))));
      box.querySelector(".st-wheel")?.style.setProperty("--rot", `${st.i * 22.5}deg`);
      box.querySelectorAll(".st-stn").forEach((g) => g.classList.toggle("lit", Number(g.dataset.s) <= st.i));
      if (!calm.matches) { scene.classList.remove("in"); void scene.offsetWidth; scene.classList.add("in"); }
      schedule();
    };
    const schedule = () => {
      clearTimeout(st.timer);
      const last = st.i >= ST_N - 1;
      if (last) st.playing = false;
      box.classList.toggle("playing", st.playing);
      box.style.setProperty("--st-dur", `${ST_DUR[st.i] || 0}ms`);
      playBtn.textContent = st.playing ? t("st_pause") : last ? t("st_replay") : t("st_play");
      playBtn.setAttribute("aria-pressed", String(!st.playing && !last));
      if (st.playing) st.timer = setTimeout(() => { if (document.body.contains(box)) show(st.i + 1, false); }, ST_DUR[st.i]);
    };
    box.addEventListener("click", (ev) => {
      const seg = ev.target.closest("[data-st]");
      const act = ev.target.closest("[data-st-do]")?.dataset.stDo;
      if (seg) { st.playing = false; return show(Number(seg.dataset.st), true); }
      if (act === "prev") { st.playing = false; show(st.i - 1, true); }
      else if (act === "next") { st.playing = false; show(st.i + 1, true); }
      else if (act === "skip") { st.playing = false; show(ST_N - 1, true); }
      else if (act === "play") {
        if (st.i >= ST_N - 1) { st.playing = true; show(0, false); } else { st.playing = !st.playing; schedule(); }
      }
    });
    box.addEventListener("keydown", (ev) => {
      if (ev.target.closest("a, input")) return;
      if (ev.key === "ArrowRight") { ev.preventDefault(); st.playing = false; show(st.i + 1, true); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); st.playing = false; show(st.i - 1, true); }
    });
    // keyboard users get a still story: once focus is inside, it stops moving on its own
    box.addEventListener("focusin", () => { if (st.playing) { st.playing = false; schedule(); } });
    show(st.i, false);
  }
  document.addEventListener("visibilitychange", () => { const st = state.story; if (document.hidden && st?.playing) { st.playing = false; clearTimeout(st.timer); const b = document.querySelector('#story [data-st-do="play"]'); if (b) { b.textContent = t("st_play"); document.getElementById("story")?.classList.remove("playing"); } } });

  async function renderList() {
    setTitle("");
    if (!state.list) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.list = await api("/api/campaigns"); } catch { return renderError(); }
    }
    const rows = state.list.map((c) => {
      const cp = c.campaign;
      const pct = cp.goal_zat ? Math.min(100, Math.round((c.raised_zat / cp.goal_zat) * 100)) : null;
      return `<li class="camp">
        <a href="#/c/${esc(cp.slug)}">
          <h3>${esc(title(cp))}</h3>
          <div class="camp-strip" data-slug="${esc(cp.slug)}"></div>
          <p class="camp-figs">
            <span class="fig-in"><b>${zec(c.raised_zat)}</b> ZEC ${t("raised")}</span>
            <span>${t("goal_of", { v: `${zec(cp.goal_zat)} ZEC` })}${pct !== null ? `, ${pct}%` : ""}</span>
            <span>${tn("donations_n", c.donations)}</span>
            ${c.spends ? `<span>${tn("spends_n", c.spends)}</span>` : ""}
          </p>
          <span class="btn card-cta" aria-hidden="true">${t("help_btn")} →</span>
        </a></li>`;
    }).join("");
    // instrument panel: live totals across every campaign
    const sum = (a) => a.reduce((s, x) => s + x, 0);
    const inZat = sum(state.list.map((c) => c.raised_zat));
    const outZat = sum(state.list.map((c) => sum(c.out_amounts)));
    const txN = sum(state.list.map((c) => c.donations + (c.spends || 0)));
    const tip = state.health?.tip_height;
    const pulses = [12, 31, 47, 63, 78, 22, 55, 88].map((p, i) =>
      `<i class="pulse${i === 6 ? " out" : ""}" data-d="${p}"></i>`).join("");
    main.innerHTML = `${storyShell()}
      <section class="b4-hero" aria-labelledby="b4-h">
        <figure class="knot" aria-hidden="true"><img src="${knotSrc()}" alt="" width="695" height="660" decoding="async">${pulses}<i class="pulse mine" id="pulse-mine"></i></figure>
        <div class="b4-col">
          <h1 id="b4-h" class="b4-h"><span>${t("b4_h1")}</span> <span>${t("b4_h2")}</span></h1>
          <p class="b4-lede">${t("b4_lede")}</p>
          <dl class="b4-panel">
            <div><dt>${t("p_in")}</dt><dd>${zec(inZat)} <small>ZEC</small></dd></div>
            <div><dt>${t("p_out")}</dt><dd>${zec(outZat)} <small>ZEC</small></dd></div>
            <div><dt>${t("p_tx")}</dt><dd>${num(txN)}</dd></div>
            <div><dt>${t("p_block")}</dt><dd id="p-tip">${tip ? num(tip) : "—"}</dd></div>
          </dl>
          <form id="home-find" class="home-find" autocomplete="off">
            <label for="hf-code">${t("hf_lbl")}</label>
            <span class="hf-row"><input id="hf-code" spellcheck="false" autocapitalize="characters" placeholder="QMG4K8YH" maxlength="12"><button class="btn">${t("hf_btn")}</button></span>
            <p class="msg" id="hf-msg" role="status"></p>
          </form>
        </div>
      </section>
      <a class="pt-home" href="#/path">
        <span class="pt-home-dots" aria-hidden="true"><i></i><i class="sep"></i><i class="sep"></i><i></i><i></i></span>
        <span class="pt-home-txt"><b>${t("pt_title")}</b> <span>${t("pt_home")}</span></span>
        <span class="pt-home-go" aria-hidden="true">→</span>
      </a>
      <p class="pb-line pb-home" id="pb-home" role="note" hidden></p>
      <section class="intro">
        <h2 class="intro-h">${t("hero")}</h2>
        <p>${t("hero_sub")}</p>
        <div class="how" aria-labelledby="how-h">
          <h2 id="how-h" class="sr-only">${t("how_title")}</h2>
          <ol class="how-steps"><li>${t("how_1")}</li><li>${t("how_2")}</li><li>${t("how_3")}</li></ol>
          <p class="how-links"><a href="#/audit">${t("how_check")}</a> <a href="#/start">${t("how_fund")}</a></p>
        </div>
      </section>
      <section class="camps" aria-labelledby="camps-h">
        <h2 id="camps-h">${t("list_title")}</h2>
        ${rows ? `<ul class="camp-list">${rows}</ul>` : `<p class="empty-note">${t("no_campaigns")} <a href="#/start">${t("how_fund")}</a></p>`}
      </section>
      <section class="kzmap" id="kzmap" aria-labelledby="map-h" hidden></section>`;
    fillMap();
    fillPayback();
    main.querySelectorAll(".pulse[data-d]").forEach((el) => { el.style.setProperty("--d", el.dataset.d); });
    main.querySelector("#home-find")?.addEventListener("submit", submitHomeFind);
    drawListStrips();
    startStory();
  }

  // the home lookup: one donor code lights its own pulse on the knot, nothing else changes
  async function submitHomeFind(ev) {
    ev.preventDefault();
    const raw = document.getElementById("hf-code").value;
    const code = normCode(raw);
    const msg = document.getElementById("hf-msg");
    const pulse = document.getElementById("pulse-mine");
    msg.className = "msg"; pulse.classList.remove("lit");
    if (!looksLikeCode(code)) { msg.textContent = codeError(raw); return; }
    try {
      const tx = await postJson("/api/lookup", { donor_code: code });
      const c = state.list.find((x) => x.campaign.slug === tx.campaign_slug);
      state.highlight = code;
      void pulse.offsetWidth; pulse.classList.add("lit");
      msg.className = "msg ok";
      msg.textContent = t("hf_found", { amount: zec(tx.amount_zat), camp: c ? title(c.campaign) : tx.campaign_slug || "" }) + " ";
      if (tx.campaign_slug) msg.insertAdjacentHTML("beforeend", `<a href="#/c/${esc(tx.campaign_slug)}">${t("help_btn")} →</a>`);
    } catch (e) {
      msg.textContent = e.status === 429 ? t("too_many") : t("not_found");
    }
  }

  function drawListStrips() {
    if (!state.list) return;
    document.querySelectorAll(".camp-strip").forEach((el) => {
      const c = state.list.find((x) => x.campaign.slug === el.dataset.slug);
      const ins = c.in_amounts.map((a) => ({ amount_zat: a }));
      const outs = c.out_amounts.map((a) => ({ amount_zat: a }));
      el.innerHTML = strip({ ins, outs, goal: c.campaign.goal_zat, width: el.clientWidth, mini: true });
    });
  }

  async function loadCampaign(slug) {
    state.camp = await api(`/api/campaigns/${encodeURIComponent(slug)}`);
    await loadRegions().catch(() => null);  // only for region names in the ledger; raw tags are shown without it
  }

  // ------------------------------------------------------------ where help comes from (core/regions.py)
  const REGION_TAG = /^\[kz:([A-Z]{3})\] ?/;

  // fetched again after 20 s, so the map and the region names follow new donations
  async function loadRegions(fresh = false) {
    const lang = state.lang, have = state.regions[lang];
    if (fresh || !have || Date.now() - have.at > 20000) {
      state.regions[lang] = await api(`/api/regions?lang=${encodeURIComponent(lang)}`);
      state.regions[lang].at = Date.now();
    }
    return state.regions[lang];
  }

  function regionByCode(code) {
    const d = state.regions[state.lang];
    return d ? d.regions.find((r) => r.code === code) : null;
  }

  // a donation note that starts with a known region tag shows the region's name, then the donor's text
  function noteHtml(note) {
    const m = REGION_TAG.exec(note || "");
    const r = m && regionByCode(m[1]);
    if (!r) return esc(note);
    const rest = note.slice(m[0].length);
    return `<span class="rg" title="${esc(r.name)}">${esc(r.short)}</span>${rest ? ` ${esc(rest)}` : ""}`;
  }

  // Kazakhstan's outline, simplified by hand to about 70 points (lon, lat): a silhouette for orientation, no inner borders
  const KZ_OUTLINE = [
    [49.2, 46.4], [48.6, 46.8], [49.0, 47.4], [48.4, 47.8], [47.2, 48.0], [46.6, 48.6], [47.1, 49.2], [46.8, 49.9],
    [47.6, 50.4], [48.6, 50.6], [48.7, 51.2], [49.9, 51.6], [50.8, 51.7], [52.2, 51.7], [53.4, 51.4], [54.6, 50.8],
    [55.7, 50.6], [56.8, 51.1], [58.4, 51.1], [59.6, 50.6], [61.4, 50.8], [61.6, 51.6], [60.4, 52.0], [60.8, 52.6],
    [61.8, 53.0], [61.0, 53.6], [61.3, 54.0], [62.8, 54.1], [65.2, 54.6], [66.8, 54.9], [68.2, 55.2], [69.2, 55.4],
    [70.8, 55.2], [71.2, 54.2], [72.2, 54.3], [73.6, 53.9], [73.4, 53.5], [74.4, 53.5], [76.3, 54.2], [77.0, 53.4],
    [78.4, 52.2], [80.0, 50.9], [80.7, 51.4], [82.0, 50.8], [83.4, 51.0], [84.3, 50.2], [85.3, 49.6], [86.8, 49.8],
    [87.3, 49.1], [86.2, 48.5], [85.6, 47.4], [83.0, 47.2], [82.2, 45.5], [79.9, 44.9], [80.5, 44.0], [80.2, 42.1],
    [79.0, 42.8], [76.0, 42.9], [74.2, 43.3], [73.5, 42.5], [71.8, 42.8], [70.9, 42.3], [70.0, 41.5], [68.4, 40.6],
    [67.9, 41.1], [66.6, 41.2], [66.0, 42.9], [65.2, 43.7], [62.0, 43.5], [61.0, 44.4], [58.5, 45.6], [56.0, 45.0],
    [56.0, 41.3], [55.4, 41.3], [54.2, 42.3], [52.9, 42.1], [52.6, 42.8], [51.3, 43.2], [50.8, 44.4], [51.3, 45.1],
    [53.0, 45.3], [53.1, 46.6], [51.2, 47.0], [49.9, 46.6],
  ];
  const MAP = { lon0: 46, lat0: 55.9, kx: 13.4, ky: 20, w: 560, h: 318 };  // kx = ky * cos(48°): a plain equirectangular sketch
  const proj = (lon, lat) => [((lon - MAP.lon0) * MAP.kx).toFixed(1), ((MAP.lat0 - lat) * MAP.ky).toFixed(1)];

  function regionMap(d) {
    const shown = d.regions.filter((r) => r.donors);
    const top = Math.max(1, ...shown.map((r) => r.donors));
    // a gentle Catmull-Rom curve through every hand-made point: the border keeps its corners and loses the zigzag
    const pts = KZ_OUTLINE.map(([lo, la]) => proj(lo, la).map(Number));
    const at = (i) => pts[(i + pts.length) % pts.length], f = (v) => v.toFixed(1), k = 1 / 8;
    const shape = `M${f(pts[0][0])},${f(pts[0][1])}` + pts.map((p, i) => {
      const a = at(i - 1), b = at(i + 1), c = at(i + 2);
      return `C${f(p[0] + (b[0] - a[0]) * k)},${f(p[1] + (b[1] - a[1]) * k)} ${f(b[0] - (c[0] - p[0]) * k)},${f(b[1] - (c[1] - p[1]) * k)} ${f(b[0])},${f(b[1])}`;
    }).join("") + "Z";
    const outline = `<defs>
        <clipPath id="kz-clip"><path d="${shape}"></path></clipPath>
        <pattern id="kz-dots" width="6.5" height="6.5" patternUnits="userSpaceOnUse"><circle class="kz-dot" cx="3.25" cy="3.25" r="1"></circle></pattern>
      </defs>
      <path class="kz" d="${shape}"></path>
      <rect class="kz-fill" width="${MAP.w}" height="${MAP.h}" fill="url(#kz-dots)" clip-path="url(#kz-clip)"></rect>`;
    // one plain yellow dot per shown region, a little larger with more donors; no glow, no labels on the map
    // (names and counts are in the list beside it and in each light's tooltip)
    const dots = shown.map((r) => {
      const [x, y] = proj(r.lon, r.lat);
      const tip = `${r.name}: ${tn("map_donors", r.donors)}, ${zec(r.raised_zat)} ZEC`;
      const rad = (2.6 + 1.2 * Math.sqrt(r.donors / top)).toFixed(2);
      const was = state.mapSeen[r.code];  // the radius shown before, so a light grows from it instead of jumping
      return `<g class="rd${was ? "" : " new"}"><title>${esc(tip)}</title>
        <circle class="ff" data-code="${esc(r.code)}" data-r="${rad}" cx="${x}" cy="${y}" r="${was || rad}"></circle></g>`;
    }).join("");
    const list = shown.sort((a, b) => b.donors - a.donors || b.raised_zat - a.raised_zat).map((r) =>
      `<li><b>${esc(r.name)}</b> <span>${tn("map_donors", r.donors)} · ${zec(r.raised_zat)} ZEC</span></li>`).join("");
    const notes = [d.hidden_donors ? tn("map_hidden", d.hidden_donors) : "", d.untagged_donors ? tn("map_untagged", d.untagged_donors) : ""]
      .filter(Boolean).map((s) => `<span>${s}</span>`).join(" ");
    return `
      <h2 id="map-h">${t("map_h")}</h2>
      <p class="map-lede">${t("map_lede", { k: num(d.min_donors) })}</p>
      <div class="map-body">
        <div class="map-box"><svg viewBox="0 0 ${MAP.w} ${MAP.h}" role="img" aria-labelledby="map-h map-sum" focusable="false">${outline}${dots}</svg></div>
        <div class="map-side">
          <p id="map-sum" class="sr-only">${shown.length ? shown.map((r) => `${r.name}: ${tn("map_donors", r.donors)}`).join("; ") : t("map_none")}</p>
          ${list ? `<ul class="map-list">${list}</ul>` : `<p class="empty-note">${t("map_none")}</p>`}
          ${notes ? `<p class="hint map-notes">${notes}</p>` : ""}
        </div>
      </div>`;
  }

  // One payback line (tools/paidreport.py payback, from the public books): mainnet ZEC received against every
  // cent of AI the service paid, and since when it pays for itself, or not yet, or which ZEC price it needs.
  // Only known shapes are shown; numbers go through num/zec, dates must look like dates.
  const PB_STATUS = ["since", "not_yet", "needs_price"];
  const pbDay = (v) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v) ? esc(v.slice(0, 10)) : "");
  const pbTime = (v) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v) ? `${esc(v.slice(0, 10))} ${esc(v.slice(11, 16))} UTC` : pbDay(v));
  function paybackHtml(p) {
    if (!p || typeof p !== "object" || !PB_STATUS.includes(p.status) || !isNum(p.revenue_main_zat) || !isNum(p.ai_cost_cents)) return "";
    const rate = isNum(p.usd_per_zec) && p.usd_per_zec > 0 ? p.usd_per_zec : null;
    let rev = `${zec(p.revenue_main_zat, 8)} ZEC`;
    if (rate && isNum(p.revenue_usd)) rev += ` ${t("pb_usd", { u: num(p.revenue_usd, 2), r: num(rate, 2), d: pbDay(p.rate_date) || "—" })}`;
    if (isNum(p.revenue_test_zat) && p.revenue_test_zat > 0) rev += ` ${t("pb_test", { z: zec(p.revenue_test_zat, 8) })}`;
    const st = p.status === "since" ? t("pb_since", { d: pbTime(p.since) || "—" })
      : p.status === "needs_price" && isNum(p.breakeven_usd_per_zec) ? t("pb_needs_price", { p: num(p.breakeven_usd_per_zec, 2) })
      : t("pb_not_yet");
    const asof = t("pb_asof", { d: pbDay(p.as_of) || "—" }) + (pbTime(p.last_paid_at) ? ` ${t("pb_last", { d: pbTime(p.last_paid_at) })}` : "");
    return `${t("pb_line", { r: rev, c: num(p.ai_cost_cents, 4) })} <b class="pb-st pb-${p.status}">${st}</b> <span class="hint">${asof}</span>`;
  }
  async function fillPayback() {
    if (state.payback === undefined) {
      try { state.payback = await api("/api/paid-reports/payback"); } catch { state.payback = null; }
    }
    const box = document.getElementById("pb-home");  // the visitor may have left the page meanwhile
    const html = paybackHtml(state.payback);
    if (box && html) { box.innerHTML = `${html} <a href="#/books">${t("bk_link")}</a>`; box.hidden = false; }
  }

  async function fillMap() {
    const box = document.getElementById("kzmap");
    if (!box) return;
    let d;
    try { d = await loadRegions(); } catch { box.hidden = true; return; }
    const now = document.getElementById("kzmap");  // the visitor may have left the page meanwhile
    if (now) { now.innerHTML = regionMap(d); now.hidden = false; growLights(now); }
  }

  // a light whose region got more donors grows to its new size over a second (CSS transition on r)
  function growLights(box) {
    requestAnimationFrame(() => box.querySelectorAll(".ff[data-r]").forEach((c) => {
      c.style.r = `${c.dataset.r}px`;
      state.mapSeen[c.dataset.code] = c.dataset.r;
    }));
  }

  async function fillRegionSelect() {
    const sel = document.getElementById("don-region");
    if (!sel) return;
    let d;
    try { d = await loadRegions(); } catch { return; }
    const keep = sel.value;
    sel.innerHTML = `<option value="">${t("region_none")}</option>` + [...d.regions]
      .sort((a, b) => a.name.localeCompare(b.name, state.lang)).map((r) => `<option value="${esc(r.code)}">${esc(r.name)}</option>`).join("");
    sel.value = keep;
  }

  async function renderCampaign(slug) {
    if (!state.camp || state.camp.campaign.slug !== slug) {
      main.innerHTML = `<p class="loading">…</p>`;
      stopPoll(); state.request = null;
      try { await loadCampaign(slug); } catch (e) { return e.status === 404 ? renderMissing() : renderError(); }
    }
    const d = state.camp, c = d.campaign;
    setTitle(title(c));
    const fig = (cls, zat, label) => `
      <div class="fig ${cls}">
        <p class="num"><span>${zec(zat)}</span> <small>ZEC</small></p>
        <p class="lbl">${label}</p>
        ${kzt(zat) ? `<p class="kzt">${kzt(zat)}</p>` : ""}
      </div>`;
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/c/${esc(c.slug)}/timeline">${t("tl_link")}</a>${(d.proposals || []).length ? ` · <a href="#/c/${esc(c.slug)}/compare">${t("cmp_title")}</a>` : ""} · <a href="#/mine">${t("mn_title")}</a></nav>
      <h1 class="camp-title">${esc(title(c))}</h1>
      <p class="cta-row"><a class="btn big cta" href="#donate" data-goto-donate>${t("cta_donate")}</a> <a class="btn ghost" href="#ver-h" data-goto-verify>${t("cta_check")}</a></p>
      <div class="figs">
        ${fig("f-in", d.raised_zat, t("raised"))}
        ${fig("f-out", d.spent_zat, t("spent"))}
        ${fig("f-bal", d.balance_zat, t("balance"))}
      </div>
      <figure class="loom">
        <div class="loom-strip" id="strip"></div>
        <div class="loom-scale"><span>0</span><span>${t("goal")}: ${zec(c.goal_zat)} ZEC${kz(c.goal_zat)}</span></div>
        <figcaption>${t("band_caption")}${kztNote() ? ` <span class="kzt-note">${kztNote()} <a href="#/no-crypto">${t("nav_nc")}</a></span>` : ""}</figcaption>
      </figure>
      ${wishesHtml(d)}
      <section class="gov" id="gov" aria-labelledby="gov-h"></section>
      <div class="cols">
        <aside class="side">
          <section class="panel donate" id="donate" aria-labelledby="don-h"></section>
          <section class="panel find" aria-labelledby="find-h">
            <h2 id="find-h">${t("find_title")}</h2>
            <form id="find-form" class="find-row" autocomplete="off">
              <label for="code-in" class="hint">${t("find_hint")}</label>
              <div class="inline">
                <input id="code-in" name="code" maxlength="24" spellcheck="false" autocapitalize="characters" placeholder="A1B2C3D4" value="${esc(state.highlight || "")}">
                <button class="btn">${t("find_btn")}</button>
              </div>
              <p class="msg" id="find-msg" role="status"></p>
            </form>
          </section>
          <section class="panel find myvote" aria-labelledby="mv-h"${d.mode === "report" ? " hidden" : ""}>
            <h2 id="mv-h">${t("mv_title")}</h2>
            <form id="mv-form" class="find-row" autocomplete="off">
              <label for="mv-code" class="hint">${t("mv_hint")}</label>
              <div class="inline">
                <input id="mv-code" name="code" maxlength="24" spellcheck="false" autocapitalize="characters" placeholder="A1B2C3D4">
                <button class="btn">${t("mv_btn")}</button>
              </div>
              <div id="mv-out" role="status" aria-live="polite"></div>
            </form>
          </section>
        </aside>
        <div class="ledgers">
          ${ledgerIn(d.in)}
          ${ledgerOut(d.out)}
        </div>
      </div>
      ${verifyBlock(d.viewing_key, d.viewing_key_birthday, d.viewing_key_sha256)}`;
    drawStrip();
    applyWidths(document.getElementById("wishes"));
    renderGov();
    renderDonate();
    bindCampaign();
  }

  // Donor wishes next to actual spending, per category (core/wishes.py). The fund decides; a wish is not an order.
  function wishesHtml(d) {
    const w = d.wishes;
    const cats = (w && w.categories) || [];
    if (!cats.length) return d.mode === "report" ? `<p class="mode-note" role="note">${t("mode_report")}</p>` : "";
    const pct = (bps) => `${num(bps / 100, 1)}%`;
    const row = (name, zat, bps, extra) => `
      <li><span class="w-name">${name}</span><span class="w-bar"><i data-w="${Math.min(100, bps / 100)}"></i></span>
        <span class="w-val">${zec(zat)} ZEC · ${pct(bps)}${extra || ""}</span></li>`;
    const rest = (zat) => (w.raised_zat ? Math.round(zat * 10000 / w.raised_zat) : 0);
    const restOut = (zat) => (w.spent_zat ? Math.round(zat * 10000 / w.spent_zat) : 0);
    const wished = cats.map((c) => row(`#${esc(c.code)} ${esc(title(c))}`, c.wished_zat, c.share_bps,
      ` · ${tn("wish_donors", c.donors)}`)).join("")
      + row(t("wish_none"), w.no_wish_zat, rest(w.no_wish_zat))
      + (w.unknown_zat ? row(t("wish_unknown"), w.unknown_zat, rest(w.unknown_zat)) : "");
    const spent = cats.map((c) => row(`#${esc(c.code)} ${esc(title(c))}`, c.spent_zat, c.spent_share_bps)).join("")
      + row(t("wish_spent_none"), w.spent_uncategorized_zat + w.spent_unknown_zat,
        restOut(w.spent_uncategorized_zat + w.spent_unknown_zat));
    return `<section class="wishes" id="wishes" aria-labelledby="wish-h">
      <h2 id="wish-h">${t("wish_title")}</h2>
      <p class="lead">${t(d.mode === "report" ? "wish_lead_report" : "wish_lead")}</p>
      <div class="w-cols">
        <div><h3>${t("wish_asked")}</h3><p class="hint">${t("wish_asked_sum", { v: zec(w.raised_zat), n: num(w.donations), k: num(w.donations_with_wish) })}</p><ul class="w-list">${wished}</ul></div>
        <div><h3>${t("wish_actual")}</h3><p class="hint">${t("wish_actual_sum", { v: zec(w.spent_zat) })}</p><ul class="w-list out">${spent}</ul></div>
      </div>
      <p class="hint">${t("wish_how")} <code>AQ1|${esc(d.campaign.slug)}|CODE|#${esc(cats[0].code)}</code></p>
    </section>`;
  }

  function ledgerIn(all) {
    // votes are listed per proposal in the cards; here they collapse into one summary row
    const rows = all.filter((tx) => !isGov(tx));
    const votes = all.filter((tx) => tx.kind === "vote");
    const delegs = all.filter((tx) => tx.kind === "deleg");
    const vzat = votes.reduce((a, x) => a + x.amount_zat, 0);
    const vsum = (votes.length ? `
      <tr class="vote-sum"><td colspan="5"><a href="#gov" data-goto-gov>${t("votes_sum", { n: num(votes.length), v: zec(vzat, 8) })} → ${t("gov_title")}</a></td></tr>` : "")
      + (delegs.length ? `
      <tr class="vote-sum"><td colspan="5"><a href="#gov" data-goto-gov>${t("delegs_sum", { n: num(delegs.length), v: zec(delegs.reduce((a, x) => a + x.amount_zat, 0), 8) })} → ${t("gov_title")}</a></td></tr>` : "");
    const body = (rows.length ? rows.map((tx) => `
      <tr id="tx-${esc(tx.txid)}" class="${tx.donor_code && tx.donor_code === state.highlight ? "mine" : ""}">
        <td class="amt" data-l="${t("col_amount")}"><b>${zec(tx.amount_zat)}</b> ZEC${kzt(tx.amount_zat) ? `<span class="kzt">${kzt(tx.amount_zat)}</span>` : ""}</td>
        <td class="when" data-l="${t("col_when")}">${when(tx.seen_at)}</td>
        <td class="code" data-l="${t("col_code")}"><span title="${t("tx")} ${esc(tx.txid)}">${tx.donor_code === state.highlight ? esc(tx.donor_code) : mask(tx.donor_code)}</span></td>
        <td class="note${tx.kind === "other" ? " other" : ""}" data-l="${t("col_note")}">${tx.kind === "other" ? esc(otherNote(tx)) : noteHtml(tx.note)}</td>
        <td class="cf ${tx.confirmations > 0 ? "" : "pend"}" data-l="${t("col_conf")}">${conf(tx.confirmations)}${exLink(tx.txid)}</td>
      </tr>`).join("") : `<tr><td colspan="5" class="empty">${t("empty_in")} <a href="#donate" data-goto-donate>${t("cta_donate")}</a></td></tr>`) + vsum;
    return `<section class="ledger l-in" aria-labelledby="in-h">
      <h2 id="in-h">${t("in_title")} <span class="count">${num(rows.length)}${votes.length ? ` · ${tn("votes_count", votes.length)}` : ""}</span></h2>
      <table><thead><tr><th>${t("col_amount")}</th><th>${t("col_when")}</th><th>${t("col_code")}</th><th>${t("col_note")}</th><th>${t("col_conf")}</th></tr></thead>
      <tbody>${body}</tbody></table></section>`;
  }

  function otherNote(tx) {
    if (!tx.note || tx.note === "no memo") return t("note_nomemo");
    if (tx.note.startsWith("AQ1 memo with an invalid")) return t("note_badmemo");
    return tx.note;
  }

  // a proposal anchor is the fund paying itself to pin a proposal's text: only the fee leaves the fund
  function anchorNote(tx) {
    const m = /^AQ1\|[^|]+\|PROP\|P(\d+)\|([0-9a-fA-F]{12})/.exec(tx.memo_raw || "");
    if (!m) return esc(tx.note);
    return `<a class="pref" href="#prop-${+m[1]}" data-goto-prop="${+m[1]}">P${+m[1]}</a> ${t("anchor_row")} <code>${esc(m[2])}…</code>`;
  }

  function ledgerOut(rows) {
    const body = rows.length ? rows.map((tx) => `
      <tr id="tx-${esc(tx.txid)}">
        <td class="amt" data-l="${t("col_amount")}"><b>${zec(tx.amount_zat)}</b> ZEC${kzt(tx.amount_zat) ? `<span class="kzt">${kzt(tx.amount_zat)}</span>` : ""}</td>
        <td class="when" data-l="${t("col_when")}">${when(tx.seen_at)}</td>
        <td class="note receipt" data-l="${t("col_receipt")}">${tx.kind === "anchor" ? anchorNote(tx) : `${spendRef(tx.memo_raw) ? `<a class="pref" href="#prop-${spendRef(tx.memo_raw)}" data-goto-prop="${spendRef(tx.memo_raw)}">P${spendRef(tx.memo_raw)}</a> ` : ""}${esc(tx.note)}`}<span class="txid">${t("tx")} ${shortTx(tx.txid)}${exLink(tx.txid)}</span></td>
        <td class="cf ${tx.confirmations > 0 ? "" : "pend"}" data-l="${t("col_conf")}">${conf(tx.confirmations)}</td>
      </tr>`).join("") : `<tr><td colspan="4" class="empty">${t("empty_out")}</td></tr>`;
    return `<section class="ledger l-out" aria-labelledby="out-h">
      <h2 id="out-h">${t("out_title")} <span class="count">${rows.length}</span></h2>
      <table><thead><tr><th>${t("col_amount")}</th><th>${t("col_when")}</th><th>${t("col_receipt")}</th><th>${t("col_conf")}</th></tr></thead>
      <tbody>${body}</tbody></table></section>`;
  }

  // "What is this?": a plain-words term with its technical name one tap away (works without hover, on phones too)
  const whatIs = (key, cls = "") => `<details class="what ${cls}"><summary>${t("vk_what")}</summary><p>${t(key)}</p></details>`;

  function verifyBlock(vk, birthday, fp) {
    const bd = birthday != null ? num(birthday) : "?";
    const rawBd = birthday != null ? String(birthday) : "<height>";
    return `<section class="verify" aria-labelledby="ver-h">
      <div class="verify-in">
        <h2 id="ver-h">${t("verify_title")}</h2>
        <p class="lead">${t("verify_lead")}</p>
        <ol class="steps">
          <li>${t("v1")}</li><li>${t("v2", { h: bd })}</li><li>${t("v3")}</li>
        </ol>
        <div class="vk">
          <div class="vk-head"><label for="vk">${t("vk_label")}</label> ${whatIs("vk_what_a", "dark")}</div>
          <textarea id="vk" readonly rows="3" spellcheck="false">${esc(vk)}</textarea>
          <div class="vk-row">
            <button class="btn light" data-copy="#vk">${t("copy")}</button>
            <p class="bday"><span>${t("birthday")}</span> <b>${bd}</b> <button class="mini-copy dark" data-copy-text="${esc(rawBd)}">${t("copy")}</button></p>
          </div>
          <p class="bday-why">${t("birthday_why")}</p>
        </div>
        <p class="vnote">${t("v_note")}</p>
        <details class="tech dark">
          <summary>${t("tech_more")}</summary>
          ${fp ? `<p class="vk-fp"><span>${t("vk_fp")}</span> <code>${esc(fp)}</code></p>` : ""}
          <div class="rescan">
            <p>${t("rescan_cli")}</p>
            <pre><code>zecd init --ufvk=&lt;ufvk&gt; --birthday=${esc(rawBd)}
zecd run</code></pre>
          </div>
        </details>
      </div>
    </section>`;
  }

  // ------------------------------------------------------------ donors decide
  const STATUS_ORDER = { open: 0, approved: 1, rejected: 2, no_votes: 3 };

  function renderGov() {
    const box = document.getElementById("gov");
    if (!box || !state.camp) return;
    if (state.camp.mode === "report") { box.hidden = true; box.innerHTML = ""; return; }  // the fund reports, no voting
    const props = [...(state.camp.proposals || [])].sort((a, b) =>
      (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9) || b.proposal.id - a.proposal.id);
    box.hidden = false;
    const head = `
      <div class="gov-head">
        <h2 id="gov-h">${t("gov_title")}</h2>
        <p class="lead">${t("gov_lead")}</p>
      </div>`;
    if (!props.length) {  // empty state: say what will happen here and what the visitor can do now
      box.innerHTML = `${head}<p class="empty-note">${t("gov_empty")} <a href="#donate" data-goto-donate>${t("cta_donate")}</a></p>`;
      return;
    }
    box.innerHTML = `${head}
      <ol class="props">${props.map(propCard).join("")}</ol>
      ${state.camp.vote_rule && state.camp.vote_rule.delegation ? delegHtml() : ""}
      <details class="recompute">
        <summary><span id="rc-h">${t("rc_title")}</span> · ${t("tech_more")}</summary>
        <ul>
          <li>${t("rc_1")}</li><li>${t("rc_2")}</li><li>${t("rc_3")}</li><li>${t("rc_4")}</li>
        </ul>
        <p>${t("rc_cmd")}</p>
        <pre><code>python -m core.governance proposals.json</code></pre>
        <p class="hint">${t("rc_json")} <a href="/api/proposals?campaign=${encodeURIComponent(state.camp.campaign.slug)}">/api/proposals?campaign=${esc(state.camp.campaign.slug)}</a></p>
      </details>`;
    applyWidths(box);
    loadQrs(box);
  }

  function bar(cls, zat, scale, label, voters) {
    const pct = scale > 0 ? Math.min(100, (zat / scale) * 100) : 0;
    return `<div class="bar ${cls}">
      <span class="bar-lbl">${label}</span>
      <span class="bar-track"><span class="bar-fill" data-w="${pct.toFixed(1)}"></span></span>
      <span class="bar-val"><b>${zec(zat)}</b> ZEC${kz(zat)} · ${tn("voters_n", voters)}</span>
    </div>`;
  }

  function propCard(r) {
    const p = r.proposal, id = Number(p.id);
    const scale = Math.max(r.eligible_zat, r.yes_zat + r.no_zat, 1);
    const deadline = r.status === "open"
      ? t("dl_open", { h: num(p.deadline_height), n: num(r.blocks_left), d: duration(r.blocks_left) })
      : t("dl_closed", { h: num(p.deadline_height) });
    const spends = r.spends.map((sp) => `
      <li class="${sp.flag ? "warn" : ""}">
        <b>${zec(sp.amount_zat)} ZEC</b>${kz(sp.amount_zat)} ${sp.milestone ? `<span class="pid">M${Number(sp.milestone)}</span> ` : ""}${esc(sp.note)}
        <a class="txid" href="#tx-${esc(sp.txid)}" data-goto-tx="${esc(sp.txid)}">${t("tx")} ${shortTx(sp.txid)}</a>${exLink(sp.txid)}
        ${sp.flag ? `<span class="flag">${t("flag_" + sp.flag)}</span>` : ""}
      </li>`).join("");
    const over = ["over_amount", "over_milestone"].filter((f) => (r.flags || []).includes(f))
      .map((f) => `<p class="flag">${t("flag_" + f)}</p>`).join("");
    const coi = p[`disclosure_${state.lang}`] || p.disclosure_en || p.disclosure_ru || p.disclosure_kk || "";
    const mss = (r.milestones || []).map((m) => `
      <li><span class="pid">M${Number(m.n)}</span> ${esc(m[`title_${state.lang}`] || m.title_en)}
        <span class="vw">${t("ms_spent", { s: zec(m.spent_zat), a: zec(m.amount_zat) })}</span></li>`).join("");
    const ANCHOR_FLAGS = ["not_anchored", "anchor_mismatch", "anchored_late"];
    const anchorFlags = r.flags.filter((f) => ANCHOR_FLAGS.includes(f)).map((f) => `<span class="flag">${t("flag_" + f)}</span>`).join(" ");
    const anchor = r.anchor && r.anchor.matches
      ? `<p class="p-anchor">${t("p_anchor", { h: num(r.anchor.block_height) })} <a class="txid" href="#tx-${esc(r.anchor.txid)}" data-goto-tx="${esc(r.anchor.txid)}">${t("tx")} ${shortTx(r.anchor.txid)}</a>${exLink(r.anchor.txid)}</p>`
      : "";
    const quorum = r.quorum_zat ? `<p class="elig">${t("p_quorum", { v: zec(r.quorum_zat) })}</p>` : "";
    // optional rules (core/governance.py VoteRule) and the recipient's declared codes: absent from older answers
    const sv = r.self_votes;
    const selfLine = sv ? `<p class="elig">${t(sv.excluded ? "p_self_excluded" : "p_self_votes", { y: zec(sv.yes_zat), n: zec(sv.no_zat), c: num(sv.recipient_codes) })}</p>` : "";
    const cf = r.conflicts;
    const conflictLine = cf ? `<p class="elig">${t(cf.excluded ? "p_conflicts_excluded" : "p_conflicts", { y: zec(cf.yes_zat), n: zec(cf.no_zat), c: num(cf.conflicted_codes) })}</p>` : "";
    const abstainLine = "abstain_zat" in r ? `<p class="elig">${t("p_abstain", { v: zec(r.abstain_zat), n: num(r.abstain_voters) })}</p>` : "";
    const dg = r.delegation;
    const delegLine = dg ? `<p class="elig">${t("p_delegated", { v: zec(dg.delegated_zat), n: num((dg.entries || []).filter((e) => e.status === "used").length) })}</p>` : "";
    const capLine = r.vote_rule && r.vote_rule.weight_cap_zat ? `<p class="elig">${t("p_weight_cap", { v: zec(r.vote_rule.weight_cap_zat) })}</p>` : "";
    const votes = r.votes.map((v) => `
      <li class="vs-${esc(v.status)}">
        <code>${mask(v.donor_code)}</code>
        <span class="vc">${choiceWord(v.choice)}</span>
        <span class="vw">${v.weight_zat ? `${zec(v.weight_zat)} ZEC${kz(v.weight_zat)}` : ""}${v.delegated_zat ? ` · ${t("vs_delegated", { v: zec(v.delegated_zat), n: num(v.delegators || 0) })}` : ""}</span>
        <span class="vst">${t("vs_" + v.status)}${v.self_vote && v.status !== "self_vote" ? ` · ${t("vs_self_vote_flag")}` : ""}${v.conflict && v.status !== "conflict" ? ` · ${t("vs_conflict_flag")}` : ""}</span>
      </li>`).join("");
    const voteUi = r.status === "open"
      ? (state.vote && state.vote.pid === id ? voteFlow(r) : `<button class="btn vote-btn" data-vote="${id}">${t("vote_btn")}</button>`)
      : "";
    return `<li class="prop st-${esc(r.status)}" id="prop-${id}">
      <div class="prop-top"><span class="pid">P${id}</span><span class="pst">${t("ps_" + r.status)}</span></div>
      <h3>${esc(p[`title_${state.lang}`] || p.title_en)}</h3>
      <dl class="prop-meta">
        <dt>${t("p_amount")}</dt><dd><b>${zec(p.amount_zat)} ZEC</b>${kzt(p.amount_zat) ? ` <span class="kzt">${kzt(p.amount_zat)}</span>` : ""}</dd>
        <dt>${t("p_recipient")}</dt><dd>${esc(p.recipient)}</dd>
        <dt>${t("p_deadline")}</dt><dd>${deadline}</dd>
        <dt>${t("p_disclosure")}</dt><dd class="p-coi">${coi ? esc(coi) : `<span class="hint">${t("p_disclosure_none")}</span>`}</dd>
      </dl>
      ${mss ? `<div class="p-milestones"><h4>${t("p_milestones")}</h4><ol>${mss}</ol></div>` : ""}
      <div class="tally">
        ${bar("yes", r.yes_zat, scale, t("yes"), r.yes_voters)}
        ${bar("no", r.no_zat, scale, t("no"), r.no_voters)}
        <p class="elig">${t("eligible", { v: zec(r.eligible_zat) })}</p>
        ${abstainLine}${quorum}${selfLine}${conflictLine}${delegLine}${capLine}
      </div>
      ${anchor}${anchorFlags ? `<p class="p-flags">${anchorFlags}</p>` : ""}
      ${spends || over ? `<div class="p-spends"><h4>${t("p_paid")}</h4><ul>${spends}</ul>${over}</div>` : ""}
      ${voteUi}
      ${votes ? `<details class="votes"><summary>${t("votes_n", { n: num(r.votes.length) })}</summary><ul>${votes}</ul></details>` : ""}
      <p class="p-foot"><a href="/api/proposals/${id}">JSON</a> · ${t("digest")} <code title="${esc(p.digest)}">${esc(p.digest.slice(0, 12))}…</code></p>
    </li>`;
  }

  function voteFlow(r) {
    const v = state.vote;
    const err = v.error ? `<p class="msg" role="alert">${esc(v.error)}</p>` : `<p class="msg" role="alert"></p>`;
    if (v.stage === "key") return `
      <form class="vote-flow" id="vote-key-form" autocomplete="off">
        <label for="vote-seed">${t("vk_enter")}</label>
        <input id="vote-seed" maxlength="24" spellcheck="false" autocapitalize="characters" placeholder="XXXX-XXXX-XXXX-XXXX" value="${esc(v.typed || "")}">
        <p class="hint">${t("vk_enter_hint")}</p>
        <p class="hint">${t("vk_none")} <a href="#donate" data-goto-donate>${t("cta_donate")}</a></p>
        ${err}
        <div class="row"><button class="btn" ${v.busy ? "disabled" : ""}>${v.busy ? t("vk_checking") : t("vk_next")}</button>
        <button type="button" class="btn ghost" data-vote-cancel>${t("cancel")}</button></div>
      </form>`;
    if (v.stage === "choose") return `
      <div class="vote-flow">
        <p>${t("vk_weight", { code: esc(v.code), v: zec(v.weight) })}</p>
        <div class="row choose">
          <button class="btn yes" data-choice="yes" ${v.busy ? "disabled" : ""}>${t("vote_yes")}</button>
          <button class="btn no" data-choice="no" ${v.busy ? "disabled" : ""}>${t("vote_no")}</button>
          ${r.vote_rule && r.vote_rule.abstain ? `<button class="btn ghost" data-choice="abstain" ${v.busy ? "disabled" : ""}>${t("vote_abstain")}</button>` : ""}
        </div>
        ${r.vote_rule && r.vote_rule.abstain ? `<p class="hint">${t(r.vote_rule.abstain_in_quorum ? "vote_abstain_hint_q" : "vote_abstain_hint")}</p>` : ""}
        ${r.delegation && (r.delegation.entries || []).some((e) => e.from === v.code) ? `<p class="hint">${t("vote_overrides_deleg")}</p>` : ""}
        ${err}
        <button type="button" class="btn ghost" data-vote-cancel>${t("cancel")}</button>
      </div>`;
    const x = v.result;
    return `
      <div class="vote-flow paid">
        <h4>${t("vote_pay", { c: choiceWord(x.choice) })}</h4>
        <p class="hint">${t("vote_pay_hint")}</p>
        <div class="qr"><img data-qr="${esc(x.uri)}" alt="QR: ${esc(x.uri)}" width="200" height="200"></div>
        <div class="uri-row">
          <a class="btn" href="${esc(x.uri)}">${t("open_wallet")}</a>
          <button class="btn ghost" data-copy-text="${esc(x.uri)}">${t("copy")}</button>
        </div>
        <dl class="plain">
          <dt>${t("address")}</dt><dd><code>${esc(x.address)}</code></dd>
          <dt>${t("amount")}</dt><dd><code>${zec(x.amount_zat, 8)} ZEC</code>${kz(x.amount_zat)}</dd>
          <dt>${t("memo")}</dt><dd><code>${esc(x.memo)}</code> <button class="mini-copy" data-copy-text="${esc(x.memo)}">${t("copy")}</button></dd>
        </dl>
        <p class="hint">${t("vote_after")}</p>
        <button type="button" class="btn ghost" data-vote-cancel>${t("done")}</button>
      </div>`;
  }

  function voteError(e) {
    const known = ["voting_closed", "stale_level", "no_weight", "bad_key", "vote_keys_used_up", "demo_read_only",
      "abstain_off", "delegation_off", "bad_delegate", "self_delegation"];
    return known.includes(e.detail) ? t("ve_" + e.detail) : t("load_error");
  }

  function refreshProp(pid) {
    renderGov();
    const el = document.getElementById(`prop-${pid}`);
    el?.querySelector("input, button[data-choice], .vote-flow")?.focus?.();
  }

  async function submitVoteKey(ev) {
    ev.preventDefault();
    const v = state.vote;
    v.typed = document.getElementById("vote-seed").value;
    const seed = VK && VK.normalize(v.typed);
    if (!seed && looksLikeCode(v.typed)) { v.error = t("ve_is_code"); return refreshProp(v.pid); }
    if (!seed) { v.error = t("ve_bad_seed"); return refreshProp(v.pid); }
    if (!VK.available()) { v.error = t("ve_no_crypto"); return refreshProp(v.pid); }
    v.busy = true; v.error = ""; refreshProp(v.pid);
    try {
      const code = await VK.donorCode(seed);
      const info = await postJson("/api/voting", { donor_code: code });
      const w = info.weights[state.camp.campaign.slug] || 0;
      v.busy = false;
      if (!w) { v.error = t("ve_no_weight"); return refreshProp(v.pid); }
      if (info.next_level > info.chain_len) { v.error = t("ve_vote_keys_used_up"); return refreshProp(v.pid); }
      Object.assign(v, { seed, code, weight: w, level: info.next_level, stage: "choose" });
    } catch (e) { v.busy = false; v.error = voteError(e); }
    refreshProp(v.pid);
  }

  // ------------------------------------------------------------ delegate my vote (VoteRule.delegation)
  // The seed stays here, as for a vote: the page derives the donor code and the one key a DELEG memo
  // reveals; the server builds the payment link. One level only, revocable, and a direct vote overrides it.
  function delegHtml() {
    const d = state.deleg || {};
    const err = `<p class="msg" role="alert">${d.error ? esc(d.error) : ""}</p>`;
    const warn = `<ul class="deleg-warn">
        <li>${t("dg_w_what")}</li><li>${t("dg_w_override")}</li><li>${t("dg_w_one_level")}</li>
        <li>${t("dg_w_key")}</li><li>${t("dg_w_public")}</li><li>${t("dg_w_deadline")}</li></ul>`;
    const x = d.result;
    const res = x ? `
      <div class="vote-flow paid">
        <h4>${x.delegate_code ? t("dg_pay", { to: esc(x.delegate_code) }) : t("dg_pay_revoke")}</h4>
        <p class="hint">${t("vote_pay_hint")}</p>
        <div class="qr"><img data-qr="${esc(x.uri)}" alt="QR: ${esc(x.uri)}" width="200" height="200"></div>
        <div class="uri-row">
          <a class="btn" href="${esc(x.uri)}">${t("open_wallet")}</a>
          <button class="btn ghost" data-copy-text="${esc(x.uri)}">${t("copy")}</button>
        </div>
        <dl class="plain">
          <dt>${t("address")}</dt><dd><code>${esc(x.address)}</code></dd>
          <dt>${t("amount")}</dt><dd><code>${zec(x.amount_zat, 8)} ZEC</code>${kz(x.amount_zat)}</dd>
          <dt>${t("memo")}</dt><dd><code>${esc(x.memo)}</code> <button class="mini-copy" data-copy-text="${esc(x.memo)}">${t("copy")}</button></dd>
        </dl>
        <p class="hint">${t("dg_after")}</p>
        <button type="button" class="btn ghost" data-deleg-reset>${t("done")}</button>
      </div>` : "";
    return `<section class="panel deleg" aria-labelledby="dg-h">
      <h3 id="dg-h">${t("dg_title")}</h3>
      <p>${t("dg_lead")}</p>
      ${warn}
      ${x ? res : `<form id="deleg-form" class="vote-flow" autocomplete="off">
        <label for="dg-seed">${t("vk_enter")}</label>
        <input id="dg-seed" maxlength="24" spellcheck="false" autocapitalize="characters" placeholder="XXXX-XXXX-XXXX-XXXX" value="${esc(d.typed || "")}">
        <label for="dg-to">${t("dg_to")}</label>
        <input id="dg-to" maxlength="12" spellcheck="false" autocapitalize="characters" placeholder="A1B2C3D4" value="${esc(d.to || "")}">
        <p class="hint">${t("dg_to_hint")}</p>
        ${err}
        <div class="row">
          <button class="btn" data-deleg-act="give" ${d.busy ? "disabled" : ""}>${d.busy ? t("vk_checking") : t("dg_give")}</button>
          <button class="btn ghost" data-deleg-act="revoke" ${d.busy ? "disabled" : ""}>${t("dg_revoke")}</button>
        </div>
      </form>`}
    </section>`;
  }

  function refreshDeleg(focusId) {
    renderGov();
    document.getElementById(focusId || "dg-seed")?.focus?.();
  }

  async function submitDeleg(ev) {
    ev.preventDefault();
    const revoke = ev.submitter?.dataset?.delegAct === "revoke";
    const d = state.deleg = state.deleg || {};
    d.typed = document.getElementById("dg-seed").value;
    d.to = document.getElementById("dg-to").value;
    d.error = "";
    const seed = VK && VK.normalize(d.typed);
    if (!seed && looksLikeCode(d.typed)) { d.error = t("ve_is_code"); return refreshDeleg(); }
    if (!seed) { d.error = t("ve_bad_seed"); return refreshDeleg(); }
    const to = revoke ? null : normCode(d.to);
    if (!revoke && !looksLikeCode(to)) { d.error = t("ve_bad_delegate"); return refreshDeleg("dg-to"); }
    if (!VK.available()) { d.error = t("ve_no_crypto"); return refreshDeleg(); }
    d.busy = true; refreshDeleg();
    try {
      const code = await VK.donorCode(seed);
      const info = await postJson("/api/voting", { donor_code: code });
      if (!info.weights[state.camp.campaign.slug]) throw { detail: "no_weight" };
      if (info.next_level > info.chain_len) throw { detail: "vote_keys_used_up" };
      const key = await VK.keyAt(seed, info.next_level);
      d.result = await postJson(`/api/campaigns/${encodeURIComponent(state.camp.campaign.slug)}/delegate`,
        { delegate_code: to, vote_key: key, level: info.next_level, lang: state.lang });
      d.typed = "";  // the seed is not kept once the link is made
    } catch (e) { d.error = voteError(e); }
    d.busy = false;
    renderGov();
    document.getElementById("dg-h")?.scrollIntoView?.({ block: "start" });
  }

  async function chooseVote(choice) {
    const v = state.vote;
    v.busy = true; v.error = ""; refreshProp(v.pid);
    try {
      const key = await VK.keyAt(v.seed, v.level);
      v.result = await postJson(`/api/proposals/${Number(v.pid)}/vote`, { choice, vote_key: key, level: v.level, lang: state.lang });
      v.seed = null;  // not needed any more
      v.stage = "pay";
    } catch (e) { v.error = voteError(e); }
    v.busy = false;
    refreshProp(v.pid);
  }

  function gotoProp(id) {
    const el = document.getElementById(`prop-${id}`);
    if (!el) return;
    el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
    el.scrollIntoView({ block: "center" });
  }

  // ------------------------------------------------------------ donate flow
  const PRESETS = [0.1, 0.25, 0.5, 1];
  let chosen = 0.25;

  // public demo: a test donation lives in the visitor's private sandbox; without one the page says it is read-only
  function sandboxNote() {
    const m = state.meta;
    if (!m.public_demo) return "";
    if (m.sandbox) return `<p class="memo-warn sandbox-note" role="note">${t("sandbox_note", { n: num(m.sandbox_ttl_min || 15) })}</p>`;
    const link = m.sandbox_url && /^https:\/\//.test(m.sandbox_url) ? ` <a href="${esc(m.sandbox_url)}" rel="noopener noreferrer">${t("sandbox_try")}</a>` : ` ${t("sandbox_try_cmd")}`;
    return `<p class="memo-warn sandbox-note" role="note">${t("ve_demo_read_only")}${link}</p>`;
  }

  function renderDonate() {
    const box = document.getElementById("donate");
    if (!box) return;
    const r = state.request;
    if (!r) {
      box.innerHTML = `
        <h2 id="don-h">${t("donate_title")}</h2>
        <form id="don-form" novalidate>
          <fieldset>
            <legend>${t("step_amount")}</legend>
            <div class="presets">
              ${PRESETS.map((v) => `<label class="chip"><input type="radio" name="amt" value="${v}" ${v === chosen ? "checked" : ""}><span>${zec(v * ZAT)} ZEC${kzt(v * ZAT) ? `<small>${kzt(v * ZAT)}</small>` : ""}</span></label>`).join("")}
            </div>
            <label class="custom"><span>${t("custom")}</span>
              <span class="unit-in"><input id="amt-custom" inputmode="decimal" placeholder="0,75" autocomplete="off"><i>ZEC</i></span>
            </label>
          </fieldset>
          <label class="note-in"><span>${t("note_label")}</span>
            <input id="don-note" maxlength="80" autocomplete="off">
            <small>${t("note_hint")}</small>
          </label>
          ${wishSelect()}
          <label class="note-in region-in"><span>${t("region_label")}</span>
            <select id="don-region"><option value="">${t("region_none")}</option></select>
            <small>${t("region_hint", { k: num(3) })}</small>
          </label>
          <p class="memo-warn" role="note">${t("memo_warn")}</p>
          ${sandboxNote()}
          <p class="msg" id="don-msg" role="alert"></p>
          <button class="btn big">${t("get_link")}</button>
          ${walletHelp()}
        </form>`;
      fillRegionSelect();
      return;
    }
    const seedTxt = r.seed ? (VK ? VK.format(r.seed) : r.seed) : "";
    // the code and the key come first: they are shown once, and the payment can wait
    box.innerHTML = `
      <h2 id="don-h" tabindex="-1">${t("donate_title")}</h2>
      <ol class="pay">
        <li>
          <h3>${t("step_code")}</h3>
          <p class="seed-lbl">${t("code_lbl")}</p>
          <p class="code-big"><span>${esc(r.donor_code)}</span><button class="mini-copy" data-copy-text="${esc(r.donor_code)}" aria-label="${t("copy")}: ${t("code_lbl")}">${t("copy")}</button></p>
          <p class="hint">${t("code_hint")}</p>
          ${r.seed ? `<div class="seed-box">
            <p class="seed-lbl">${t("seed_label")}</p>
            <p class="seed"><code>${esc(seedTxt)}</code><button class="mini-copy" data-copy-text="${esc(seedTxt)}" aria-label="${t("copy")}: ${t("seed_label")}">${t("copy")}</button></p>
            <p class="hint">${t(r.seed_local ? "seed_hint" : "seed_hint_server")}</p>
          </div>` : ""}
          <p class="save-warn">${t("save_warn")}</p>
          <button class="btn ghost" data-copy-text="${esc(t("both_text", { code: r.donor_code, key: seedTxt || "—" }))}">${t("copy_both")}</button>
        </li>
        <li>
          <h3>${t("step_pay")}</h3>
          <p class="hint">${t("scan")}</p>
          <div class="qr"><img data-qr="${esc(r.uri)}" alt="${t("qr_alt")}" width="220" height="220"></div>
          <p class="memo-warn" role="note">${t("memo_warn")}</p>
          <div class="uri-row">
            <a class="btn" href="${esc(r.uri)}">${t("open_wallet")}</a>
            <button class="btn ghost" data-copy-text="${esc(r.uri)}" aria-label="${t("copy")}: ${t("step_pay")}">${t("copy")}</button>
          </div>
          ${r.crowd && r.crowd.similar != null ? `<p class="crowd" role="note">${t(r.crowd.blends ? "crowd_blend" : "crowd_few", { n: num(r.crowd.similar) })}${r.crowd.blends ? "" : ` <button class="mini-copy" id="new-code">${t("crowd_new")}</button>`}</p>` : ""}
          <details class="manual">
            <summary>${t("manual")}</summary>
            <dl class="plain">
              <dt>${t("address")}</dt><dd><code>${esc(r.address)}</code> <button class="mini-copy" data-copy-text="${esc(r.address)}" aria-label="${t("copy")}: ${t("address")}">${t("copy")}</button></dd>
              <dt>${t("amount")}</dt><dd><code>${zec(r.amount_zat, 8)} ZEC</code>${kz(r.amount_zat)}</dd>
              <dt>${t("memo")}</dt><dd><code>${esc(r.memo)}</code> <button class="mini-copy" data-copy-text="${esc(r.memo)}" aria-label="${t("copy")}: ${t("memo")}">${t("copy")}</button></dd>
            </dl>
          </details>
          ${walletHelp()}
        </li>
      </ol>
      ${sandboxNote()}
      <p class="status ${r.done ? "ok" : "wait"}" role="status">${r.done ? `${t("received")}${state.camp.mode === "report" ? "" : ` <a href="#gov" data-goto-gov>${t("to_vote")} →</a>`}` : t("waiting")}</p>
      <button class="btn ghost" id="don-again">${t("new_request")}</button>`;
    loadQrs(box);
    if (!r.done) box.querySelector("#don-h")?.focus({ preventScroll: true });  // keyboard and screen-reader users land on the new panel
  }

  // a donor may name one of the fund's categories; it goes into the memo as #code (core/wishes.py)
  function wishSelect() {
    const cats = (state.camp && state.camp.wishes && state.camp.wishes.categories) || [];
    if (!cats.length) return "";
    return `<label class="note-in wish-in"><span>${t("wish_label")}</span>
            <select id="don-wish"><option value="">${t("wish_pick_none")}</option>${cats.map((c) => `<option value="${esc(c.code)}"${state.wish === c.code ? " selected" : ""}>${esc(title(c))}</option>`).join("")}</select>
            <small>${t("wish_hint")}</small>
          </label>`;
  }

  // for someone who has never held a coin: what a wallet is, which ones work, and (off main net) that coins are test coins
  function walletHelp() {
    const test = state.meta.chain === "mock" || state.meta.network !== "mainnet";
    return `<details class="wallet-help"><summary>${t("wallet_q")}</summary><p>${t("wallet_a")}</p>${test ? `<p>${t("wallet_test")}</p>` : ""}</details>`;
  }

  function parseAmount(s) {
    const v = parseFloat(String(s).replace(/\s/g, "").replace(",", "."));
    return Number.isFinite(v) && v > 0 ? Math.round(v * ZAT) : null;
  }

  async function submitDonate(ev) {
    ev.preventDefault();
    const f = ev.target;
    const custom = f.querySelector("#amt-custom").value.trim();
    const picked = f.querySelector("input[name=amt]:checked");
    const zat = custom ? parseAmount(custom) : picked ? Math.round(parseFloat(picked.value) * ZAT) : null;
    const msg = f.querySelector("#don-msg");
    if (!zat) { msg.textContent = t("amount_error"); return; }
    if (picked) chosen = parseFloat(picked.value);
    const btn = f.querySelector("button.big");
    btn.disabled = true; msg.className = "msg"; msg.textContent = t("making_key");
    try {
      const region = f.querySelector("#don-region")?.value || "";
      const text = f.querySelector("#don-note").value.trim();
      // an optional region tag goes in front of the note, on chain like the note itself (core/regions.py)
      state.note = /^[A-Z]{3}$/.test(region) ? `[kz:${region}]${text ? ` ${text}` : ""}` : text;
      state.wish = f.querySelector("#don-wish")?.value || "";
      state.request = await requestWithKey(zat, state.note);
    } catch (e) { msg.textContent = e.detail === "demo_read_only" ? t("ve_demo_read_only") : t("load_error"); btn.disabled = false; return; }
    renderDonate();
    document.getElementById("donate").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    startPoll();
  }

  // The vote key seed is made here, in the browser; the server only learns the donor code derived from it.
  async function requestWithKey(zat, note) {
    const url = `/api/campaigns/${encodeURIComponent(state.camp.campaign.slug)}/request`;
    const post = (body) => postJson(url, body);
    const base = { amount_zat: zat, note, lang: state.lang };
    if (state.wish) base.wish = state.wish;
    if (!VK || !VK.available()) {
      const r = await post(base);  // no WebCrypto: the server makes the seed and returns it once
      return { ...r, seed: r.vote_key, seed_local: false };
    }
    for (let i = 0; i < 4; i++) {
      const seed = VK.generateSeed();
      const code = await VK.donorCode(seed);
      try {
        const r = await post({ ...base, donor_code: code });
        return { ...r, seed, seed_local: true };
      } catch (e) { if (e.status !== 409) throw e; }
    }
    throw new Error("no code");
  }

  function startPoll() {
    stopPoll();
    let fails = 0;
    const note = (down) => {
      const el = document.querySelector("#donate .status.wait");
      if (el) el.textContent = down ? t(navigator.onLine === false ? "offline_wait" : "wait_down") : t("waiting");
    };
    state.pollTimer = setInterval(async () => {
      const r = state.request;
      if (!r || r.done) return stopPoll();
      try {
        await postJson("/api/lookup", { donor_code: r.donor_code });
        r.done = true; stopPoll();
        state.highlight = r.donor_code;
        await loadCampaign(r.campaign_slug);
        await renderCampaign(r.campaign_slug);
        // the page was rebuilt: bring the donor back to the "received" message instead of leaving them lost
        document.querySelector("#donate .status")?.scrollIntoView({ block: "center" });
      } catch (e) {
        // 404 means "not seen yet"; anything else (no answer, 5xx) is the server, not the payment
        const down = !e.status || e.status >= 500;
        const was = fails >= 3;
        fails = down ? fails + 1 : 0;
        if (fails === 3 || (was && !down)) note(!was);
      }
    }, 4000);
  }
  function stopPoll() { if (state.pollTimer) clearInterval(state.pollTimer); state.pollTimer = null; }

  // ------------------------------------------------------------ find my donation
  // donor codes (8) and vote keys (16) use the same letters; people mix them up, so say which one is needed
  const normCode = (raw) => String(raw || "").trim().toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
  const looksLikeCode = (raw) => /^[0-9A-HJKMNP-TV-Z]{8}$/.test(normCode(raw));
  const looksLikeKey = (raw) => /^[0-9A-HJKMNP-TV-Z]{16}$/.test(normCode(raw));
  const codeError = (raw) => (looksLikeKey(raw) ? t("code_is_key") : t("bad_code"));

  // "Check my vote": the answer comes from the public ledger and tallies already on this page, so the
  // donor code never leaves the browser; the vote-key seed is never asked for and is refused if pasted
  function myVoteHtml(code) {
    const d = state.camp;
    const gifts = (d.in || []).filter((tx) => tx.kind === "donation" && tx.donor_code === code);
    const okZat = gifts.filter((tx) => tx.confirmations > 0).reduce((a, tx) => a + tx.amount_zat, 0);
    const votes = [];
    for (const r of d.proposals || []) for (const v of r.votes || []) if (v.donor_code === code) votes.push([r, v]);
    if (!gifts.length && !votes.length) return `<p class="msg">${t("mv_none")}</p>`;
    const items = votes.map(([r, v]) => {
      const id = Number(r.proposal.id);
      const why = v.status !== "counted" ? v.status : (v.capped_from_zat ? "capped" : "");
      const choice = v.choice === "yes" ? t("yes") : v.choice === "no" ? t("no") : v.choice === "abstain" ? t("abstain") : esc(v.choice);
      return `<li class="${v.status === "counted" ? "" : "warn"}"><a class="pref" href="#prop-${id}" data-goto-prop="${id}">P${id}</a> ${esc(r.proposal[`title_${state.lang}`] || r.proposal.title_en)}
        · ${choice} · ${t("mv_level", { n: num(v.level) })} · <b>${t(v.status === "counted" ? "mv_counted" : "mv_not_counted")}</b>${v.weight_zat && v.status === "counted" ? ` ${zec(v.weight_zat)} ZEC` : ""}
        ${why ? `<span class="hint">${t("mv_why_" + why)}</span>` : ""}</li>`;
    }).join("");
    return `<p class="msg ok">${t("mv_gifts", { n: num(gifts.length), v: zec(okZat) })}</p>
      ${items ? `<ul class="mv-list">${items}</ul>` : `<p class="hint">${t("mv_no_votes")}</p>`}
      <p class="hint">${t("mv_local")}</p>`;
  }

  function submitMyVote(ev) {
    ev.preventDefault();
    const input = document.getElementById("mv-code");
    const out = document.getElementById("mv-out");
    if (looksLikeKey(input.value)) { input.value = ""; out.innerHTML = `<p class="msg" role="alert">${t("mv_is_key")}</p>`; return; }
    const code = normCode(input.value);
    if (!looksLikeCode(code)) { out.innerHTML = `<p class="msg">${esc(codeError(input.value))}</p>`; return; }
    out.innerHTML = myVoteHtml(code);
  }

  async function submitFind(ev) {
    ev.preventDefault();
    const raw = document.getElementById("code-in").value;
    const code = normCode(raw);
    const msg = document.getElementById("find-msg");
    msg.className = "msg";
    if (!looksLikeCode(code)) { msg.textContent = codeError(raw); return; }
    try {
      const tx = await postJson("/api/lookup", { donor_code: code });
      if (tx.campaign_slug && tx.campaign_slug !== state.camp.campaign.slug) {
        state.highlight = code; location.hash = `#/c/${tx.campaign_slug}`; return;
      }
      state.highlight = code;
      await loadCampaign(state.camp.campaign.slug);
      await renderCampaign(state.camp.campaign.slug);
      const m = document.getElementById("find-msg");
      m.className = "msg ok";
      m.textContent = `${t("found")} ${zec(tx.amount_zat)} ZEC, ${when(tx.seen_at)}, ${conf(tx.confirmations)}. `;
      // the code goes to the receipt page through memory, never through the URL
      m.insertAdjacentHTML("beforeend", `<a href="#/audit" data-receipt-code="${esc(code)}">${t("find_receipt")} →</a>`);
      glide(document.getElementById("strip"));
    } catch (e) {
      msg.textContent = e.status === 429 ? t("too_many") : t("not_found");
    }
  }

  // ------------------------------------------------------------ audit page: report files and receipts
  // Everything shown here comes from core/audit.py, which reads chain rows only. The page also
  // hashes the JSON file it downloaded and compares it with the published SHA-256.
  async function sha256Hex(buf) {
    if (!window.crypto?.subtle) return null;
    const d = await crypto.subtle.digest("SHA-256", buf);
    return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  async function loadAudit(month) {
    const q = month ? `?month=${encodeURIComponent(month)}` : "";
    const manifest = await api(`/api/report${q}`);
    const r = await fetch(`/api/report/report.json${q}`, { referrerPolicy: "no-referrer" });
    if (!r.ok) throw new Error("report");
    const buf = await r.arrayBuffer();
    const hash = await sha256Hex(buf);
    const doc = JSON.parse(new TextDecoder().decode(buf));
    state.audit = { month: month || "", manifest, doc, hashOk: hash === null ? null : hash === manifest.files["report.json"].sha256 };
  }

  async function renderAudit() {
    setTitle(t("audit_title"));
    if (!state.audit) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { await loadAudit(""); } catch { return renderError(); }
    }
    if (!state.list) { try { state.list = await api("/api/campaigns"); } catch { state.list = []; } }
    const { manifest: m, doc } = state.audit;
    const q = m.month ? `?month=${encodeURIComponent(m.month)}` : "";
    const fund = doc.period.fund;
    const files = ["report.csv", "report.json"].map((n) => `
      <li>
        <p class="file-head"><a href="/api/report/${n}${q}" download>${n}</a> <span class="hint">${num(m.files[n].bytes)} B</span>
          ${n === "report.json" && state.audit.hashOk ? `<span class="ok-mark">✓ ${t("rep_hash_ok")}</span>` : ""}</p>
        <p><span class="sr-only">SHA-256 </span><code class="sha">${esc(m.files[n].sha256)}</code></p>
      </li>`).join("");
    const months = m.months.map((x) => `<option value="${esc(x)}" ${x === m.month ? "selected" : ""}>${esc(x)}</option>`).join("");
    // on the demo chain the testnet command still applies to the real fund key in infra/
    const demo = state.meta.chain === "mock";
    const rp = state.meta.replay;  // the recorded run: its own key file, nothing live to compare with
    const bday = demo ? "$(cat infra/fund.birthday.txt)" : (state.meta.viewing_key_birthday ?? "<birthday>");
    const apiArg = demo || rp ? "" : ` --api ${location.origin}`;
    const ufvkFile = rp && /^[\w./-]+$/.test(rp.ufvk_file || "") ? rp.ufvk_file : "infra/fund.ufvk.txt";
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a></nav>
      <h1 class="camp-title">${t("audit_title")}</h1>
      <p class="audit-lead">${t("audit_lead")}</p>
      <section class="panel check3" aria-labelledby="chk-h">
        <h2 id="chk-h">${t("chk_title")}</h2>
        <ol class="how-steps">
          <li>${t("chk_1")} <a href="/api/report/report.csv${q}" download>report.csv</a></li>
          <li>${t("chk_2")} ${whatIs("vk_what_a")}</li>
          <li>${t("chk_3")} <a href="#rc2-h" data-goto-receipt>${t("rc2_title")} ↓</a></li>
        </ol>
        <p class="hint"><a href="#/verify">${t("vf_link")}</a></p>
      </section>
      <div class="audit-cols">
        <section class="panel report" aria-labelledby="rep-h">
          <h2 id="rep-h">${t("rep_title")}</h2>
          <p class="hint">${t("rep_lead")}</p>
          <p class="hint">${t("rep_pool_note")}</p>
          <div class="rep-period">
            <label for="rep-month">${t("rep_period")}</label>
            <select id="rep-month"><option value="" ${m.month ? "" : "selected"}>${t("rep_all")}</option>${months}</select>
            <span class="hint">${t("rep_heights", { a: num(m.from_height), b: num(m.as_of_height) })} · ${esc(m.network)}</span>
          </div>
          <dl class="rep-figs">
            <div><dt>${t("rep_in")}</dt><dd><b>${zec(fund.in_zat)}</b> ZEC</dd></div>
            <div><dt>${t("rep_out")}</dt><dd><b>${zec(fund.out_zat)}</b> ZEC</dd></div>
            <div><dt>${t("rep_bal")}</dt><dd><b>${zec(doc.closing.fund.balance_zat)}</b> ZEC</dd></div>
            <div><dt>${t("rep_rows_lbl")}</dt><dd><b>${num(fund.rows)}</b></dd></div>
          </dl>
          <ul class="files" aria-label="${t("rep_title")}">${files}
            <li><p class="file-head"><a href="/api/report/SHA256SUMS${q}" download>SHA256SUMS</a></p><p class="hint">${t("rep_sums")}</p></li>
          </ul>
          <p>${t("rep_cmd")}</p>
          <pre><code>${esc(m.command)}</code></pre>
        </section>
        <section class="panel rcpt find" aria-labelledby="rc2-h">
          <h2 id="rc2-h">${t("rc2_title")}</h2>
          <p class="hint">${t("rc2_lead")}</p>
          <form id="rc-form" class="find-row" autocomplete="off">
            <label for="rc-code" class="sr-only">${t("col_code")}</label>
            <div class="inline">
              <input id="rc-code" name="code" maxlength="12" spellcheck="false" autocapitalize="characters" placeholder="A1B2C3D4" value="${esc(state.receiptCode || "")}">
              <button class="btn">${t("rc2_btn")}</button>
            </div>
            <p class="msg" id="rc-msg" role="status"></p>
          </form>
          <div id="rc-out" aria-live="polite">${state.receipt ? receiptHtml(state.receipt) : ""}</div>
        </section>
      </div>
      <section class="recompute self" aria-labelledby="v2-h">
        <h2 id="v2-h">${t("ver2_title")}</h2>
        <ol>
          <li>${t("ver2_1")}<pre><code>python -m core.audit verify --mock</code></pre></li>
          <li>${t("ver2_2")}<pre><code>python -m core.audit verify --ufvk ${esc(ufvkFile)} --birthday ${esc(bday)}${esc(apiArg)}</code></pre></li>
          <li>${t("ver2_3")}<pre><code>${esc(m.command)}</code></pre></li>
        </ol>
      </section>`;
  }

  function campTitle(slug) {
    const c = (state.list || []).find((x) => x.campaign.slug === slug);
    return c ? title(c.campaign) : slug;
  }

  function receiptHtml(r) {
    const gifts = r.donations.map((g) => `
      <li>
        <p class="rc-line"><b>${zec(g.amount_zat)} ZEC</b> · ${esc(campTitle(g.campaign))} · ${g.block_height != null ? t("rc2_block", { h: num(g.block_height) }) : t("pending")}</p>
        <p class="txid">${t("tx")} <code>${esc(g.txid)}</code>${exLink(g.txid)}</p>
        <p class="${g.in_total ? "ok-mark" : "wait-mark"}">${g.in_total ? `✓ ${t("rc2_in_total", { c: esc(campTitle(g.campaign)), v: zec(g.campaign_raised_zat) })}` : t("rc2_pending")}</p>
      </li>`).join("");
    const props = r.proposals.map((p) => {
      const last = p.votes[p.votes.length - 1];
      const how = p.counted_as ? `✓ ${t("rc2_counted", { c: t(p.counted_as) })}, ${zec(p.counted_weight_zat)} ZEC`
        : last ? t("rc2_not_counted", { s: t("vs_" + last.status) }) : t("rc2_not_voted");
      const ttl = (p.titles && (p.titles[state.lang] || p.titles.en)) || p.title_en;
      return `<li><p class="rc-line"><span class="pid">P${Number(p.id)}</span> ${esc(ttl)} <span class="pst-inline">${t("ps_" + p.status)}</span></p>
        <p class="rc-how">${t("rc2_weight", { v: zec(p.weight_zat) })} · ${how}</p>
        <p class="hint">${t("yes")} ${zec(p.yes_zat)} ZEC · ${t("no")} ${zec(p.no_zat)} ZEC</p></li>`;
    }).join("");
    return `
      <h3>${t("rc2_gifts")} · <code>${esc(r.donor_code)}</code></h3>
      <ul class="rc-list">${gifts}</ul>
      ${props ? `<h3>${t("rc2_props")}</h3><ul class="rc-list">${props}</ul>` : ""}
      <p class="hint">${t("rc2_sha")}: <code class="sha">${esc(r.sha256)}</code></p>
      <button type="button" class="btn ghost" data-dl-receipt>${t("rc2_dl")}</button>`;
  }

  async function submitReceipt(ev) {
    ev.preventDefault();
    const raw = document.getElementById("rc-code").value;
    const code = normCode(raw);
    const msg = document.getElementById("rc-msg");
    msg.className = "msg";
    state.receiptCode = code;
    if (!looksLikeCode(code)) { msg.textContent = codeError(raw); return; }
    try {
      state.receipt = await postJson("/api/receipt", { donor_code: code });
      document.getElementById("rc-out").innerHTML = receiptHtml(state.receipt);
      msg.textContent = "";
    } catch (e) {
      state.receipt = null;
      document.getElementById("rc-out").innerHTML = "";
      msg.textContent = e.status === 429 ? t("too_many") : t("rc2_none");
    }
  }

  function downloadReceipt() {
    const r = state.receipt;
    if (!r) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 1) + "\n"], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url; a.download = `ashyq-qor-receipt-${r.donor_code}.json`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // ------------------------------------------------------------ wiring
  function drawStrip() {
    const el = document.getElementById("strip");
    if (!el || !state.camp) return;
    const d = state.camp;
    el.innerHTML = strip({ ins: d.in.filter((x) => !isGov(x)).reverse(), outs: d.out.filter((x) => x.kind !== "anchor").reverse(), goal: d.campaign.goal_zat, width: el.clientWidth, highlight: state.highlight });
  }

  function bindCampaign() {
    main.querySelector("#find-form")?.addEventListener("submit", submitFind);
  }

  main.addEventListener("submit", (ev) => {
    if (ev.target.id === "don-form") submitDonate(ev);
    else if (ev.target.id === "vote-key-form") submitVoteKey(ev);
    else if (ev.target.id === "deleg-form") submitDeleg(ev);
    else if (ev.target.id === "rc-form") submitReceipt(ev);
    else if (ev.target.id === "mv-form") submitMyVote(ev);
    else if (ev.target.id === "ai-form") submitAi(ev);
    else if (ev.target.id === "ai-find-form") submitAiFind(ev);
    else if (ev.target.id === "mine-form") submitMine(ev);
  });
  main.addEventListener("change", async (ev) => {
    if (ev.target.id !== "rep-month") return;
    try { await loadAudit(ev.target.value); } catch { return renderError(); }
    await renderAudit();
    document.getElementById("rep-month")?.focus();
  });
  main.addEventListener("input", (ev) => {
    if (ev.target.id === "amt-custom" && ev.target.value) main.querySelectorAll("input[name=amt]").forEach((r) => (r.checked = false));
  });
  main.addEventListener("click", async (ev) => {
    const st = ev.target.closest(".st");
    if (st) {
      const row = document.getElementById(`tx-${st.dataset.tx}`);
      if (row) {
        main.querySelectorAll("tr.flash").forEach((r) => r.classList.remove("flash"));
        row.classList.add("flash");
        row.scrollIntoView({ block: "center" });
      }
      return;
    }
    if (ev.target.closest("[data-dl-receipt]")) { downloadReceipt(); return; }
    const tp = ev.target.closest("[data-tl-prop]");
    if (tp) {  // from the timeline to the proposal's card on the campaign page
      ev.preventDefault();
      const pid = tp.dataset.tlProp;
      location.hash = `#/c/${state.camp.campaign.slug}`;
      setTimeout(() => gotoProp(pid), 60);
      return;
    }
    const rl = ev.target.closest("[data-receipt-code]");
    if (rl) { ev.preventDefault(); state.receiptCode = rl.dataset.receiptCode; state.receipt = null; location.hash = "#/audit"; return; }
    if (ev.target.id === "new-code") {
      ev.target.disabled = true;
      try { const r = state.request; stopPoll(); state.request = await requestWithKey(r.amount_zat, state.note || ""); renderDonate(); startPoll(); }
      catch { ev.target.disabled = false; }
      return;
    }
    if (ev.target.id === "don-again") { stopPoll(); state.request = null; renderDonate(); return; }
    if (ev.target.id === "ai-sim") { simulateAi(ev.target); return; }
    if (ev.target.id === "ai-again") { stopAiPoll(); state.aiQuote = null; state.aiView = null; drawAi(); document.getElementById("ai-camp")?.focus(); return; }
    const vb = ev.target.closest("[data-vote]");
    if (vb) { state.vote = { pid: +vb.dataset.vote, stage: "key" }; refreshProp(state.vote.pid); return; }
    if (ev.target.closest("[data-deleg-reset]")) { state.deleg = null; refreshDeleg(); return; }
    if (ev.target.closest("[data-vote-cancel]")) { const pid = state.vote?.pid; state.vote = null; renderGov(); if (pid) gotoProp(pid); return; }
    const ch = ev.target.closest("[data-choice]");
    if (ch && state.vote) { chooseVote(ch.dataset.choice); return; }
    if (ev.target.closest("[data-goto-gov]")) { ev.preventDefault(); document.getElementById("gov")?.scrollIntoView({ block: "start" }); return; }
    if (ev.target.closest("[data-goto-donate]")) { ev.preventDefault(); deepLink("donate"); return; }
    if (ev.target.closest("[data-goto-verify]")) { ev.preventDefault(); document.getElementById("ver-h")?.scrollIntoView({ block: "start" }); return; }
    if (ev.target.closest("[data-goto-receipt]")) { ev.preventDefault(); document.getElementById("rc2-h")?.scrollIntoView({ block: "start" }); document.getElementById("rc-code")?.focus({ preventScroll: true }); return; }
    if (ev.target.closest("[data-retry]")) { state.list = null; state.camp = null; state.audit = null; state.mine = null; route(); return; }
    if (ev.target.closest("[data-mine-clear]")) {  // forget what was typed and what was found
      ["mn-code", "mn-txid"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
      const out = document.getElementById("mn-out"); if (out) out.innerHTML = "";
      document.getElementById("mn-code")?.focus(); return;
    }
    const gp = ev.target.closest("[data-goto-prop]");
    if (gp) { ev.preventDefault(); gotoProp(gp.dataset.gotoProp); return; }
    const gt = ev.target.closest("[data-goto-tx]");
    if (gt) {
      ev.preventDefault();
      const row = document.getElementById(`tx-${gt.dataset.gotoTx}`);
      if (row) { main.querySelectorAll("tr.flash").forEach((r) => r.classList.remove("flash")); row.classList.add("flash"); row.scrollIntoView({ block: "center" }); }
      return;
    }
    const cp = ev.target.closest("[data-copy], [data-copy-text]");
    if (cp) {
      const text = cp.dataset.copyText ?? document.querySelector(cp.dataset.copy).value;
      const ok = await copyText(text);
      const old = cp.textContent; cp.textContent = t(ok ? "copied" : "copy_manual"); cp.classList.add(ok ? "done" : "failed");
      if (!ok) selectSource(cp, text);
      setTimeout(() => { cp.textContent = old; cp.classList.remove("done", "failed"); }, ok ? 1600 : 6000);
    }
  });

  // true only if the text really reached the clipboard; otherwise the caller selects it for a manual copy
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back */ }
    const ta = document.createElement("textarea"); ta.value = text; ta.setAttribute("readonly", "");
    ta.style.cssText = "position:fixed;top:0;left:0;opacity:0"; document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    ta.remove();
    return ok;
  }
  function selectSource(btn, text) {
    const input = btn.dataset.copy ? document.querySelector(btn.dataset.copy) : null;
    const box = input || btn.parentElement?.querySelector("code, span, input, textarea");
    if (!box) return;
    if (box.select) { box.focus(); box.select(); }
    else { const r = document.createRange(); r.selectNodeContents(box); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); }
  }
  window.__copyText = copyText;

  // ------------------------------------------------------------ campaign timeline
  // Donations, proposals, votes, decisions and spends in one chronological list, built from the same
  // campaign answer the page already has (every item is a chain row or a rule applied to chain rows).
  function timelineEvents(d) {
    const seen = new Map([...d.in, ...d.out].map((x) => [x.txid + x.direction, x]));
    const at = (txid, dir) => seen.get(txid + dir)?.seen_at || null;
    const ev = [];
    for (const tx of d.in) {
      if (isGov(tx)) continue;  // votes are listed below with their proposal, weight and status
      ev.push({ h: tx.block_height, at: tx.seen_at, kind: tx.kind === "donation" ? "donation" : "other", tx });
    }
    for (const tx of d.out) {
      if (tx.kind === "anchor") continue;  // shown as the proposal's "text pinned" event
      ev.push({ h: tx.block_height, at: tx.seen_at, kind: "spend", tx, pid: spendRef(tx.memo_raw) });
    }
    for (const r of d.proposals || []) {
      const p = r.proposal, pid = Number(p.id);
      if (r.anchor && r.anchor.matches) ev.push({ h: r.anchor.block_height, at: at(r.anchor.txid, "out"), kind: "proposal", r, pid, txid: r.anchor.txid });
      else ev.push({ h: null, at: p.created_at, kind: "proposal", r, pid, offchain: true });
      for (const v of r.votes) ev.push({ h: v.block_height, at: at(v.txid, "in"), kind: "vote", r, pid, v, txid: v.txid });
      if (r.status !== "open") ev.push({ h: p.deadline_height, at: null, kind: "decision", r, pid });
    }
    const ORDER = { proposal: 0, donation: 1, other: 1, vote: 2, decision: 3, spend: 4 };
    const key = (e) => (e.h == null ? Infinity : e.h);
    return ev.sort((a, b) => key(a) - key(b) || ORDER[a.kind] - ORDER[b.kind] || String(a.at).localeCompare(String(b.at)));
  }

  function timelineItem(e) {
    const pref = (pid) => `<a class="pref" href="#/c/${esc(state.camp.campaign.slug)}" data-tl-prop="${pid}">P${pid}</a>`;
    const ptitle = (r) => esc(r.proposal[`title_${state.lang}`] || r.proposal.title_en);
    const txline = (txid) => (txid ? `<span class="txid">${t("tx")} ${shortTx(txid)}${exLink(txid)}</span>` : "");
    let body = "";
    if (e.kind === "donation" || e.kind === "other") {
      const tx = e.tx;
      body = `<p><b>${zec(tx.amount_zat)} ZEC</b>${e.kind === "donation" ? ` · <code>${mask(tx.donor_code)}</code>` : ""}${tx.note ? ` · ${esc(e.kind === "other" ? otherNote(tx) : tx.note)}` : ""}</p>${txline(tx.txid)}`;
    } else if (e.kind === "spend") {
      body = `<p><b>${zec(e.tx.amount_zat)} ZEC</b> ${e.pid ? pref(e.pid) + " " : ""}${esc(e.tx.note)}</p>${txline(e.tx.txid)}`;
    } else if (e.kind === "proposal") {
      body = `<p>${pref(e.pid)} ${ptitle(e.r)} · <b>${zec(e.r.proposal.amount_zat)} ZEC</b></p>
        <p class="hint">${e.offchain ? t("tl_not_anchored") : t("tl_anchored")} · ${t("tl_deadline", { h: num(e.r.proposal.deadline_height) })}</p>${txline(e.txid)}`;
    } else if (e.kind === "vote") {
      const v = e.v;
      body = `<p>${pref(e.pid)} <code>${mask(v.donor_code)}</code> ${choiceWord(v.choice)}${v.weight_zat ? ` · ${zec(v.weight_zat)} ZEC` : ""} · <span class="vst">${t("vs_" + v.status)}</span></p>${txline(v.txid)}`;
    } else if (e.kind === "decision") {
      const r = e.r;
      body = `<p>${pref(e.pid)} ${ptitle(r)}: <b>${t("ps_" + r.status)}</b></p>
        <p class="hint">${t("yes")} ${zec(r.yes_zat)} ZEC · ${t("no")} ${zec(r.no_zat)} ZEC${"abstain_zat" in r ? ` · ${t("abstain")} ${zec(r.abstain_zat)} ZEC` : ""}</p>`;
    }
    const place = e.h != null ? t("tl_block", { h: num(e.h) }) : e.offchain ? t("tl_offchain") : t("pending");
    return `<li class="tl tl-${e.kind}">
      <p class="tl-meta"><span class="tl-kind">${t("tl_" + e.kind)}</span> <span>${place}</span>${e.at ? ` <span class="tl-when">${when(e.at)}</span>` : ""}</p>
      ${body}</li>`;
  }

  async function renderTimeline(slug) {
    if (!state.camp || state.camp.campaign.slug !== slug) {
      main.innerHTML = `<p class="loading">…</p>`;
      stopPoll(); state.request = null;
      try { await loadCampaign(slug); } catch (e) { return e.status === 404 ? renderMissing() : renderError(); }
    }
    const d = state.camp, c = d.campaign;
    setTitle(`${t("tl_title")}: ${title(c)}`);
    const ev = timelineEvents(d);
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/c/${esc(c.slug)}">${esc(title(c))}</a></nav>
      <h1 class="camp-title">${t("tl_title")}</h1>
      <p class="audit-lead">${t("tl_lead")}</p>
      <ol class="timeline">${ev.map(timelineItem).join("") || `<li class="empty">${t("empty_in")}</li>`}</ol>`;
  }

  // proposals side by side and spending over time (web/compare.js); same data as the campaign page
  async function renderCompare(slug) {
    if (!state.camp || state.camp.campaign.slug !== slug) {
      main.innerHTML = `<p class="loading">…</p>`;
      stopPoll(); state.request = null;
      try { await loadCampaign(slug); } catch (e) { return e.status === 404 ? renderMissing() : renderError(); }
    }
    if (!state.list) { try { state.list = await api("/api/campaigns"); } catch { /* the switch to other campaigns is optional */ } }
    setTitle(`${t("cmp_title")}: ${title(state.camp.campaign)}`);
    const h = { t, tn, zec, esc, num, kzt, title, lang: state.lang };
    main.innerHTML = window.AqCompare ? AqCompare.render(state.camp, h, state.list) : `<p class="flag" role="alert">${t("load_error")}</p>`;
  }
  // #/compare: the first campaign that has proposals
  async function renderCompareIndex() {
    try { state.list = await api("/api/campaigns"); } catch { return renderError(); }
    const first = state.list.find((x) => x.proposals) || state.list[0];
    if (!first) { main.innerHTML = `<div class="void"><h1>${t("cmp_title")}</h1><p>${t("cmp_empty")}</p></div>`; return; }
    location.replace(`#/c/${encodeURIComponent(first.campaign.slug)}/compare`);
  }

  function renderMissing() { main.innerHTML = `<div class="void"><h1>${t("no_campaign")}</h1><p><a class="btn" href="#/">${t("all")}</a></p></div>`; }
  function renderNotFound() { main.innerHTML = `<div class="void"><h1>${t("route_missing")}</h1><p><a class="btn" href="#/">${t("all")}</a></p></div>`; }
  function renderError() {
    main.innerHTML = `<div class="void"><h1>${t(navigator.onLine === false ? "offline_error" : "load_error")}</h1><p><button type="button" class="btn" data-retry>${t("retry")}</button></p></div>`;
  }

  // ------------------------------------------------------------ for funds: how to open a fundraiser, propose, report
  function renderFund() {
    setTitle(t("f_title"));
    const step = (n) => `<li><h2>${t(`f${n}_t`)}</h2><p>${t(`f${n}`)}</p>${n === 3 ? `<pre><code>AQ1|&lt;slug&gt;|OUT|P&lt;N&gt;|&lt;receipt&gt;</code></pre><p class="hint">${t("f3_after")}</p>` : ""}</li>`;
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a></nav>
      <h1 class="camp-title">${t("f_title")}</h1>
      <p class="audit-lead">${t("f_lead")} <a href="#/no-crypto">${t("nc_title")}</a></p>
      <ol class="fund-steps">${[1, 2, 3].map(step).join("")}</ol>
      <section class="panel fund-pub" aria-labelledby="fpub-h">
        <h2 id="fpub-h">${t("f_pub_t")}</h2>
        <ul><li>${t("f_pub_yes")}</li><li>${t("f_pub_no")}</li></ul>
        <p class="flag">${t("f_warn")}</p>
      </section>
      <details class="tech recompute">
        <summary>${t("f_ops")}</summary>
        <p>${t("f_ops_lead")}</p>
        <pre><code>python infra/live.py propose --draft 1 --hours 48
python infra/live.py spend --proposal 1 --receipt "Invoice 4471: 120 kg of food"
python infra/live.py status</code></pre>
      </details>
      <p><a class="btn" href="#/">${t("f_cta")}</a></p>`;
  }

  // for a fund that does not deal in crypto: what the fund and the donor do, how ZEC becomes tenge
  function renderNoCrypto() {
    setTitle(t("nc_title"));
    const d = datedRate();
    const rate = state.meta.zec_kzt > 0 ? t("kzt_rate", { r: num(state.meta.zec_kzt) })
      : d ? t("nc_rate", { d: esc(d.date), r: num(d.kzt_per_zec), s: esc(String(d.source || "").slice(0, 200)) }) : t("nc_no_rate");
    const list = (k, n) => `<ul>${Array.from({ length: n }, (_, i) => `<li>${t(`${k}${i + 1}`)}</li>`).join("")}</ul>`;
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/start">${t("nav_funds")}</a></nav>
      <h1 class="camp-title">${t("nc_title")}</h1>
      <p class="audit-lead">${t("nc_lead")}</p>
      <section class="panel" aria-labelledby="nc-fund-h"><h2 id="nc-fund-h">${t("nc_fund_t")}</h2>${list("nc_fund", 3)}</section>
      <section class="panel" aria-labelledby="nc-donor-h"><h2 id="nc-donor-h">${t("nc_donor_t")}</h2>${list("nc_donor", 3)}
        <p><a href="#/mine">${t("mn_title")}</a></p></section>
      <section class="panel" aria-labelledby="nc-tenge-h"><h2 id="nc-tenge-h">${t("nc_tenge_t")}</h2>${list("nc_tenge", 3)}
        <p class="hint" id="nc-rate">${rate}</p></section>
      <section class="panel" aria-labelledby="nc-not-h"><h2 id="nc-not-h">${t("nc_not_t")}</h2>${list("nc_not", 3)}</section>
      <p><a class="btn" href="#/start">${t("nc_cta")}</a></p>`;
  }

  // the offline helper (core/ask.py): a stored, checked answer with its sources, or an honest "I do not know"
  // auditor pack check in the browser: web/verify.js (loaded on first visit), Web Crypto, no network
  function renderVerify() {
    setTitle(t("vf_title"));
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/audit">${t("audit_title")}</a></nav>
      <h1 class="camp-title">${t("vf_title")}</h1>
      <p class="audit-lead">${t("vf_lead")}</p>
      <section class="panel vf" aria-labelledby="vf-h">
        <h2 id="vf-h" class="sr-only">${t("vf_title")}</h2>
        <label for="vf-file" class="hint">${t("vf_pick")}</label>
        <input id="vf-file" type="file" accept=".zip,.json,application/zip,application/json">
        <p class="vf-drop" id="vf-drop">${t("vf_drop")}</p>
        <p class="inline"><button type="button" class="btn ghost" data-vf="sample">${t("vf_sample")}</button>
          <button type="button" class="btn ghost" data-vf="tampered">${t("vf_tampered")}</button></p>
        <div id="vf-out" class="vf-out" role="region" aria-live="polite" aria-atomic="true" aria-label="${t("vf_title")}" tabindex="-1"></div>
      </section>
      <section class="panel"><h2>${t("vf_not_t")}</h2><ul><li>${t("vf_not1")}</li><li>${t("vf_not2")}</li><li>${t("vf_not3")}</li></ul></section>`;
    const out = document.getElementById("vf-out"), drop = document.getElementById("vf-drop");
    const lib = () => window.AqVerify ? Promise.resolve() : new Promise((ok, no) => {
      const s = document.createElement("script"); s.src = "verify.js"; s.onload = ok; s.onerror = no; document.head.appendChild(s); });
    async function run(getBytes) {
      out.innerHTML = `<p class="hint">${t("vf_busy")}</p>`;
      try {
        await lib();
        const r = await AqVerify.verify(await AqVerify.read(await getBytes()));
        const fail = r.lines.find((l) => l.st === "FAIL"), warn = r.lines.some((l) => l.st === "WARN" && l.name !== "wallet balance");
        const head = fail ? t("vf_bad", { what: `${fail.name}: ${fail.detail}` }) : warn ? t("vf_okwarn") : t("vf_ok");
        out.innerHTML = `<p class="vf-head ${fail ? "vf-no" : "vf-yes"}">${fail ? "✗" : "✓"} ${esc(head)}</p>
          ${fail ? "" : `<p>${t("vf_counts", { r: r.counts.rows, d: r.counts.donations, v: r.counts.votes, s: r.counts.spends })}</p>`}
          <ul class="vf-lines">${r.lines.map((l) => `<li class="vf-${l.st.toLowerCase()}"><b>${l.st}</b> ${esc(l.name)} <span class="hint">${esc(l.detail)}</span></li>`).join("")}</ul>`;
      } catch (e) { out.innerHTML = `<p class="flag" role="alert">${t("vf_err", { e: esc(e.message || e) })}</p>`; }
      out.focus({ preventScroll: true });
    }
    const sample = () => window.__SAMPLE_PACK__ ? Promise.resolve(new TextEncoder().encode(JSON.stringify(window.__SAMPLE_PACK__))) : fetch("sample-pack.json").then((r) => { if (!r.ok) throw new Error("sample-pack.json"); return r.arrayBuffer(); }).then((b) => new Uint8Array(b));
    const file = (f) => run(async () => new Uint8Array(await f.arrayBuffer()));
    document.getElementById("vf-file").addEventListener("change", (ev) => { if (ev.target.files[0]) file(ev.target.files[0]); });
    main.querySelector(".vf").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-vf]"); if (!b) return;
      if (b.dataset.vf === "sample") run(sample);
      else run(async () => { await lib(); const d = JSON.parse(new TextDecoder().decode(await sample())); const tw = window.__SAMPLE_TAMPER__ || ["50000000", "50000001"]; return AqVerify.tamper(d, "ledger.csv", tw[0], tw[1]); });
    });
    ["dragover", "dragenter"].forEach((n) => drop.addEventListener(n, (ev) => { ev.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((n) => drop.addEventListener(n, () => drop.classList.remove("over")));
    drop.addEventListener("drop", (ev) => { ev.preventDefault(); if (ev.dataTransfer.files[0]) file(ev.dataTransfer.files[0]); });
  }

  function renderAsk() {
    setTitle(t("ask_title"));
    const chips = [1, 2, 3].map((n) => `<li><button type="button" class="btn ghost" data-ask="${esc(t("ask_ex" + n))}">${t("ask_ex" + n)}</button></li>`).join("");
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a></nav>
      <h1 class="camp-title">${t("ask_title")}</h1>
      <p class="audit-lead">${t("ask_lead")}</p>
      <section class="panel find ask" aria-labelledby="ask-h">
        <h2 id="ask-h" class="sr-only">${t("ask_title")}</h2>
        <form id="ask-form" class="find-row" autocomplete="off">
          <label for="ask-in" class="hint">${t("ask_label")}</label>
          <div class="inline"><input id="ask-in" name="q" maxlength="400" required spellcheck="false"><button class="btn">${t("ask_btn")}</button></div>
        </form>
        <p class="hint">${t("ask_ex_t")}</p>
        <ul class="ask-ex">${chips}</ul>
        <div id="ask-out" class="ask-out" role="region" aria-live="polite" aria-atomic="true" aria-label="${t("ask_title")}"></div>
      </section>`;
    const out = document.getElementById("ask-out"), input = document.getElementById("ask-in");
    const link = (u) => (/^https:\/\//.test(u) ? `<a href="${esc(u)}" rel="noopener noreferrer" target="_blank">${esc(u.replace(/^https:\/\//, ""))}</a>` : `<code>${esc(u)}</code>`);
    const list = (srcs) => `<ul class="ask-src">${srcs.map((u) => `<li>${link(u)}</li>`).join("")}</ul>`;
    async function go(q) {
      q = q.trim();
      if (!q) { input.focus(); return; }
      input.value = q;
      out.innerHTML = `<p class="hint">${t("ask_busy")}</p>`;
      try {
        const r = await api(`/api/ask?q=${encodeURIComponent(q)}&lang=${state.lang}`);
        if (r.answered) {
          out.innerHTML = `<p class="ask-a">${esc(r.answer)}</p>${r.note ? `<p class="hint">${esc(r.note)}</p>` : ""}
            <h3 class="ask-h">${t("ask_src")}</h3>${list(r.sources)}<p class="hint">${t("ask_note")} ${t("ask_conf", { p: Math.round(r.confidence * 100) })}</p>`;
        } else {
          const sim = (r.suggestions || []).map((x) => `<li><button type="button" class="btn ghost" data-ask="${esc(x)}">${esc(x)}</button></li>`).join("");
          out.innerHTML = `<h3 class="ask-h">${t("ask_unknown_t")}</h3><p>${esc(r.answer)}</p><p class="hint">${t("ask_look")}</p>${list(r.sources)}
            ${sim ? `<p class="hint">${t("ask_similar")}</p><ul class="ask-ex">${sim}</ul>` : ""}`;
        }
      } catch { out.innerHTML = `<p class="flag" role="alert">${t("ask_err")}</p>`; }
    }
    document.getElementById("ask-form").addEventListener("submit", (ev) => { ev.preventDefault(); go(input.value); });
    main.querySelector(".ask").addEventListener("click", (ev) => { const b = ev.target.closest("[data-ask]"); if (b) go(b.dataset.ask); });
  }

  // ------------------------------------------------------------ paid AI report (#/ai, api/paidreports.py)
  // Pay a little ZEC with a memo, get a campaign's audit in plain words. The report is visible only to whoever
  // holds its code (the nonce, sent in POST bodies, never in a URL); the books below are totals only.
  // A quote may also be for a pre-vote brief of one proposal (memo AQ1 BRF <slug>:P<id>): same price and flow.
  const AI_DONE = ["delivered", "expired", "unknown_campaign", "unknown_proposal", "conflict", "duplicate"];
  let aiTimer = null;
  function stopAiPoll() { if (aiTimer) clearInterval(aiTimer); aiTimer = null; }
  const cents = (c) => num(Number(c) || 0, 4);

  function aiStatus(v) {
    if (!v) return { ok: false, text: t("ai_st_quoted") };
    const n = num(v.needs_confirmations || 1);
    switch (v.status) {
      case "quoted": return { ok: false, text: t("ai_st_quoted") };
      case "expired": return { ok: false, text: t("ai_st_expired") };
      case "waiting": return { ok: false, text: t("ai_st_waiting", { c: num(v.confirmations || 0), n }) };
      case "underpaid": return { ok: false, text: t("ai_st_underpaid", { m: zec(v.missing_zat || 0, 8) }) };
      case "paid": return { ok: false, text: t(v.held ? "ai_st_held" : "ai_st_paid", { c: num(v.confirmations || 1) }) };
      case "delivered": return { ok: true, text: t("ai_st_delivered") };
      case "unknown_campaign": return { ok: false, text: t("ai_st_unknown") };
      case "unknown_proposal": return { ok: false, text: t("ai_st_unknown_p") };
      default: return { ok: false, text: t("ai_st_other") };
    }
  }

  function aiProp(pid) {
    const r = (state.aiProps || []).find((x) => Number(x.proposal.id) === Number(pid));
    return r ? r.proposal : null;
  }

  // a brief: the (possibly reworded) summary, then the facts exactly as computed, one per line
  function aiBriefBody(v, lang) {
    const [summary, ...rest] = String(v.text || "").split("\n\n");
    const lines = rest.join("\n\n").split("\n").filter((x) => x.trim());
    return `
        <p class="ai-text" lang="${lang}">${esc(summary)}</p>
        ${lines.length ? `<h3>${t("ai_brief_facts")}</h3>
        <ul class="ai-facts" lang="${lang}">${lines.map((x) => `<li>${/^\s/.test(x) ? `<code>${esc(x.trim())}</code>` : esc(x)}</li>`).join("")}</ul>` : ""}`;
  }

  function aiReportHtml(v) {
    if (!v || v.status !== "delivered") return "";
    const lang = LANGS.includes(v.lang) ? v.lang : state.lang;
    const brief = v.kind === "brief";
    const p = brief ? aiProp(v.proposal) : null;
    const head = brief ? t("ai_brief_h", { p: `P${num(v.proposal)}`, t: esc(p ? title(p) : campTitle(v.campaign)) })
      : t("ai_rep_h", { c: esc(campTitle(v.campaign)) });
    return `
      <article class="panel ai-report" aria-labelledby="ai-rep-h">
        <h2 id="ai-rep-h" tabindex="-1">${head}</h2>
        ${brief ? aiBriefBody(v, lang) : `<p class="ai-text" lang="${lang}">${esc(v.text)}</p>`}
        <p class="ai-check" role="note">${t("ai_checked", { h: num(v.as_of_height || 0) })}</p>
        <p class="hint">${t((v.source === "model" || v.source === "model_retry") ? "ai_src_model" : "ai_src_template", { b: esc(v.backend || "none") })} ${t("ai_cost", { c: cents(v.charged_cents) })}</p>
        ${v.reused === true ? `<p class="ai-reused" role="note">${t("ai_reused")}</p>` : ""}
        ${v.demo ? `<p class="memo-warn" role="note">${t("ai_demo_report")}</p>` : ""}
        ${v.note ? `<details class="tech"><summary>${t("ai_tech")}</summary><p><code>${esc(v.note)}</code></p></details>` : ""}
      </article>`;
  }

  function aiBooksHtml(b) {
    if (!b) return "";
    const sf = b.self_funding === "yes" ? "ai_sf_yes" : b.self_funding === "no" ? "ai_sf_no" : b.self_funding === "unknown" ? "ai_sf_unknown" : "ai_sf_none";
    return `
      <section class="panel ai-books" aria-labelledby="ai-books-h">
        <h2 id="ai-books-h">${t("ai_books_h")}${b.demo ? ` <small class="ai-demo-tag">${t("ai_demo_tag")}</small>` : ""}</h2>
        <p class="hint">${t("ai_books_lead")}</p>
        <dl class="plain">
          <dt>${t("ai_b_reports")}</dt><dd>${num(b.reports)} (${t("ai_b_delivered", { n: num(b.delivered) })})</dd>
          <dt>${t("ai_b_revenue")}</dt><dd>${zec(b.revenue_zat, 8)} ZEC${b.revenue_cents != null ? ` ≈ ${cents(b.revenue_cents)} ${t("ai_cents")}` : ""}</dd>
          <dt>${t("ai_b_cost")}</dt><dd>${cents(b.ai_cost_cents)} ${t("ai_cents")}</dd>
          <dt>${t("ai_b_self")}</dt><dd>${t(sf)}</dd>
          ${b.daily_cap_cents ? `<dt>${t("ai_b_cap")}</dt><dd>${t("ai_b_cap_v", { s: cents(b.spent_today_cents), c: cents(b.daily_cap_cents) })}</dd>` : ""}
        </dl>
      </section>`;
  }

  // the static snapshot: reports that were really paid for (tools/snapshot.py recorded_reports), read-only,
  // with no buyer code; every string escaped, a txid linked only if it is 64 hex characters
  function aiRecordedHtml(d) {
    const list = Array.isArray(d?.reports) ? d.reports : [];
    if (!list.length) return "";
    const items = list.map((r) => {
      const lang = LANGS.includes(r.lang) ? r.lang : "";
      const what = [bkProduct(r.product), r.campaign ? esc(campTitle(r.campaign)) : "", lang ? t("ai_lang_" + lang) : "", bkNet(r.network)].filter(Boolean).join(" · ");
      const w = r.paid_at && !isNaN(toDate(r.paid_at)) ? `${esc(String(r.paid_at).slice(0, 10))} ${esc(String(r.paid_at).slice(11, 16))} UTC` : t("zcg_unknown");
      return `<li class="ai-rec"><h3>${what}</h3>
        <p class="hint">${bkTx(r.txid, r.network, d)}</p>
        <p class="hint">${t("ai_rec_meta", { w, c: bkCents(r.charged_cents), s: bkSource(r.source) })}</p>
        ${typeof r.text === "string" && r.text ? `<p class="ai-text"${lang ? ` lang="${lang}"` : ""}>${esc(r.text)}</p>` : `<p class="hint">${t("ai_rec_notext")}</p>`}</li>`;
    }).join("");
    return `<section class="panel ai-recorded" aria-labelledby="ai-rec-h"><h2 id="ai-rec-h">${t("ai_rec_h")}</h2>
      <p class="hint">${t("ai_rec_lead")}</p><ul class="ai-rec-list">${items}</ul>
      <p><a href="#/books">${t("bk_link")}</a></p></section>`;
  }

  // "What is sent to the AI": the sample report's prompt exactly as core.paid_report.prompt_preview builds it
  // (the same code as a real paid call, run offline on the recorded live run; frozen with the books export).
  // Every string from the data is escaped; the price is in ZEC, in tenge only with a dated rate on record.
  function aiSentHtml(d) {
    const by = d && typeof d === "object" && d.by_lang && typeof d.by_lang === "object" ? d.by_lang : null;
    const v = by ? by[state.lang] || by.en : null;
    if (!v || typeof v.prompt !== "string") {
      return `<section class="panel ai-sent" aria-labelledby="ai-sent-h"><h2 id="ai-sent-h">${t("ai_sent_h")}</h2>
        <p class="ai-sent-none" role="note">${t("ai_sent_never")}</p><p class="hint">${t("ai_sent_missing")}</p></section>`;
    }
    const lang = LANGS.includes(v.lang) ? v.lang : state.lang;
    const facts = Array.isArray(v.facts) ? v.facts.map((x) => `<li><code>${esc(x)}</code></li>`).join("") : "";
    const price = isNum(d.price_zat) ? zec(d.price_zat, 8) : "0.001";
    const r = d.kzt_rate;
    const kzt = r && isNum(r.kzt_per_zec) && r.kzt_per_zec > 0 && typeof r.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(r.date)
      ? t("ai_sent_kzt", { k: num((isNum(d.price_zat) ? d.price_zat : 100000) / 1e8 * r.kzt_per_zec, 0), d: esc(r.date), s: esc(String(r.source || "").slice(0, 200)) })
      : t("ai_sent_no_kzt");
    return `
      <section class="panel ai-sent" aria-labelledby="ai-sent-h">
        <h2 id="ai-sent-h">${t("ai_sent_h")}</h2>
        <p>${t("ai_sent_lead", { c: esc(typeof d.titles?.[lang] === "string" ? d.titles[lang] : campTitle(String(d.campaign ?? ""))), h: nOr(v.as_of_height) })}</p>
        <p class="ai-sent-none" role="note">${t("ai_sent_never")}</p>
        <p class="ai-price">${t("ai_price", { p: price })} <span class="hint">${kzt}</span></p>
        <h3>${t("ai_sent_instr")}</h3>
        <pre class="ai-pre" lang="${lang}" tabindex="0"><code>${esc(v.instruction)}</code></pre>
        <h3>${t("ai_sent_input")}</h3>
        <pre class="ai-pre" lang="${lang}" tabindex="0"><code>${esc(v.input_text)}</code></pre>
        <h3>${t("ai_sent_facts")}</h3>
        <ul class="ai-sent-facts">${facts}</ul>
        <details class="tech"><summary>${t("ai_sent_whole")}</summary><pre class="ai-pre" lang="${lang}" tabindex="0"><code>${esc(v.prompt)}</code></pre></details>
        <p class="hint">${t("ai_sent_model", { m: esc(v.model), c: nOr(v.authorization_cents, 4) })} ${t("ai_sent_retry")} <code>${esc(v.retry_instruction)}</code></p>
        <p class="hint">${t("ai_sent_repro")} <code>python -m tools paidreport prompt --lang ${lang}</code></p>
      </section>`;
  }

  function aiBuyHtml(o) {
    const q = state.aiQuote;
    if (!q) {
      const camps = (state.list || []).map((x) => `<option value="${esc(x.campaign.slug)}">${esc(title(x.campaign))}</option>`).join("");
      const props = (state.aiProps || []).map((r) => `<option value="${esc(r.proposal.campaign_slug)}:P${Number(r.proposal.id)}">${t("ai_brief_opt", { p: `P${num(r.proposal.id)}`, t: esc(title(r.proposal)) })}</option>`).join("");
      const langs = LANGS.map((l) => `<label class="chip"><input type="radio" name="ai-lang" value="${l}" ${l === state.lang ? "checked" : ""}><span>${t("ai_lang_" + l)}</span></label>`).join("");
      return `
        <form id="ai-form" novalidate>
          <label class="note-in"><span>${t("ai_pick")}</span>
            <select id="ai-camp">${camps}${props ? `<optgroup label="${t("ai_brief_group")}">${props}</optgroup>` : ""}</select>
          </label>
          ${props ? `<p class="hint">${t("ai_brief_lead")}</p>` : ""}
          <fieldset>
            <legend>${t("ai_lang")}</legend>
            <div class="presets">${langs}</div>
          </fieldset>
          <p class="ai-price">${t("ai_price", { p: zec(o.price_zat, 8) })}</p>
          ${o.cap_reached ? `<p class="flag" role="status">${t("ai_cap_reached")}</p>` : ""}
          <p class="msg" id="ai-msg" role="alert"></p>
          <button class="btn big" ${o.cap_reached ? "disabled" : ""}>${t("ai_get")}</button>
        </form>`;
    }
    const st = aiStatus(state.aiView);
    return `
      <h3 id="ai-pay-h" tabindex="-1">${q.kind === "brief"
        ? t("ai_pay_brief_h", { p: `P${num(q.proposal)}`, c: esc(campTitle(q.campaign)), l: t("ai_lang_" + q.lang) })
        : t("ai_pay_h", { c: esc(campTitle(q.campaign)), l: t("ai_lang_" + q.lang) })}</h3>
      <p class="ai-price">${t("ai_price", { p: zec(q.amount_zat, 8) })}</p>
      <div class="qr"><img data-qr="${esc(q.uri)}" alt="${t("ai_qr_alt")}" width="220" height="220"></div>
      <div class="uri-row">
        <a class="btn" href="${esc(q.uri)}">${t("open_wallet")}</a>
        <button class="btn ghost" data-copy-text="${esc(q.uri)}" aria-label="${t("copy")}: ${t("ai_link")}">${t("copy")}</button>
      </div>
      <p class="memo-warn" role="note">${t("ai_memo_warn")}</p>
      <dl class="plain">
        <dt>${t("memo")}</dt><dd><code class="ai-memo">${esc(q.memo)}</code> <button class="mini-copy" data-copy-text="${esc(q.memo)}" aria-label="${t("copy")}: ${t("memo")}">${t("copy")}</button></dd>
        <dt>${t("amount")}</dt><dd><code>${zec(q.amount_zat, 8)} ZEC</code></dd>
        <dt>${t("address")}</dt><dd><code>${esc(q.address)}</code> <button class="mini-copy" data-copy-text="${esc(q.address)}" aria-label="${t("copy")}: ${t("address")}">${t("copy")}</button></dd>
        <dt>${t("ai_code")}</dt><dd><code>${esc(q.nonce)}</code> <button class="mini-copy" data-copy-text="${esc(q.nonce)}" aria-label="${t("copy")}: ${t("ai_code")}">${t("copy")}</button></dd>
      </dl>
      <p class="hint">${t("ai_code_hint")}</p>
      ${walletHelp()}
      <p id="ai-status" class="status ${st.ok ? "ok" : "wait"}" role="status" aria-live="polite">${st.text}</p>
      ${o.demo ? `<button type="button" class="btn ghost" id="ai-sim" ${state.aiView && state.aiView.status !== "quoted" ? "hidden" : ""}>${t("ai_simulate")}</button>` : ""}
      <button type="button" class="btn ghost" id="ai-again">${t("ai_again")}</button>`;
  }

  function drawAi() {
    const o = state.aiOffer || { enabled: false };
    const demo = o.demo ? `<p class="memo-warn" role="note">${t("ai_demo")}</p>` : "";
    const off = { public_demo: "ai_off_demo", snapshot: "ai_off_snapshot" }[o.why_off] || "ai_off";
    const body = !o.enabled
      ? `<section class="panel" aria-labelledby="ai-off-h"><h2 id="ai-off-h">${t("ai_off_h")}</h2><p>${t(off)}</p></section>
         <section class="panel" aria-labelledby="ai-try-h"><h2 id="ai-try-h">${t("ai_try_h")}</h2><p>${t("ai_try_p")}</p>
           <ul><li>${t("ai_try_sim")}<br><code>python -m tools trylive</code></li>
           <li>${t("ai_try_test")}<br><code>python -m tools trylive --testnet</code></li></ul>
           <p class="hint">${t("ai_try_nohost")} <code>docs/TRY_IT.md</code></p></section>
         ${o.recorded ? `${aiRecordedHtml(state.aiRecorded)}<div id="ai-books">${aiBooksHtml(state.aiBooks)}</div>` : ""}`
      : `<section class="panel ai-buy" aria-labelledby="ai-buy-h"><h2 id="ai-buy-h">${t("ai_buy_h")}</h2>${aiBuyHtml(o)}</section>
         <div id="ai-report">${aiReportHtml(state.aiView)}</div>
         <section class="panel find" aria-labelledby="ai-find-h">
           <h2 id="ai-find-h">${t("ai_find_h")}</h2>
           <form id="ai-find-form" class="find-row" autocomplete="off">
             <label for="ai-nonce" class="hint">${t("ai_find_label")}</label>
             <div class="inline"><input id="ai-nonce" maxlength="16" spellcheck="false" autocapitalize="characters"><button class="btn">${t("ai_find_btn")}</button></div>
           </form>
           <p class="msg" id="ai-find-msg" role="alert"></p>
         </section>
         <div id="ai-books">${aiBooksHtml(state.aiBooks)}</div>`;
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/audit">${t("audit_title")}</a></nav>
      <h1 class="camp-title">${t("ai_title")}</h1>
      <p class="audit-lead">${t("ai_lead")}</p>
      <p><a href="#/books">${t("bk_link")}</a></p>
      ${demo}${body}
      ${aiProbeHtml(state.aiProbe)}
      ${aiSentHtml(state.books?.ai_input)}`;
    loadQrs(main);
  }

  // the last real Overpay inference probe (python -m tools overpay-status, docs/runs/overpay-status.json), as recorded
  function aiProbeHtml(d) {
    if (!d || typeof d !== "object" || !d.probed_at) return "";
    const key = { delivered: "ai_op_delivered", rejected: "ai_op_rejected", error: "ai_op_error" }[d.outcome] || "ai_op_notconf";
    const rows = (Array.isArray(d.attempts) ? d.attempts : []).map((a) => `<li><code>${esc(a.model || "-")}</code>: ${esc(a.outcome || "")}${a.reason_code ? ` (<code>${esc(a.reason_code)}</code>)` : ""}, ${cents(a.charged_cents)} ${t("ai_cents")}</li>`).join("");
    return `
      <section class="panel ai-probe" aria-labelledby="ai-op-h">
        <h2 id="ai-op-h">${t("ai_op_h")}</h2>
        <p class="hint">${t("ai_op_lead")}</p>
        <dl class="plain">
          <dt>${t("ai_op_when")}</dt><dd><time datetime="${esc(d.probed_at)}">${esc(when(d.probed_at) || d.probed_at)}</time></dd>
          <dt>${t("ai_op_result")}</dt><dd><span class="status ${d.outcome === "delivered" ? "ok" : "wait"}">${t(key)}</span>${d.model ? ` <code>${esc(d.model)}</code>` : ""}</dd>
          <dt>${t("ai_op_answer")}</dt><dd><code>${esc(String(d.answer || "").slice(0, 400))}</code></dd>
          <dt>${t("ai_op_cost")}</dt><dd>${cents(d.charged_cents)} ${t("ai_cents")}</dd>
        </dl>
        ${rows ? `<details class="tech"><summary>${t("ai_op_models", { n: num(d.attempts.length) })}</summary><ul>${rows}</ul></details>` : ""}
        <p class="hint">${t("ai_op_cmd")} <code>python -m tools overpay-status</code></p>
      </section>`;
  }

  async function loadAiBooks() {
    try { state.aiBooks = await api("/api/paid-reports/books"); } catch { state.aiBooks = null; }
  }

  async function renderAi() {
    setTitle(t("ai_title"));
    if (!state.aiOffer) main.innerHTML = `<p class="loading">…</p>`;
    try { state.aiOffer = await api("/api/paid-reports/offer"); } catch { state.aiOffer = { enabled: false, why_off: "off" }; }
    if (state.aiOffer.enabled) {
      if (!state.list) { try { state.list = await api("/api/campaigns"); } catch { state.list = []; } }
      try { state.aiProps = await api("/api/proposals"); } catch { state.aiProps = []; }
      if (!Array.isArray(state.aiProps)) state.aiProps = [];
      await loadAiBooks();
    } else if (state.aiOffer.recorded) {
      try { state.aiRecorded = await api("/api/paid-reports/recorded"); } catch { state.aiRecorded = null; }
      await loadAiBooks();
    }
    // the prompt view comes with the public books export (only the static snapshot serves it; elsewhere it says so)
    if (!state.books) { try { state.books = await api("/api/paid-reports/ledger"); } catch { state.books = null; } }
    try { state.aiProbe = await api("/api/overpay-status"); } catch { state.aiProbe = null; }
    drawAi();
    if (state.aiQuote && !AI_DONE.includes(state.aiView?.status)) startAiPoll();
  }

  // only the status line, the demo button and the report change while the page waits: focus stays where it is
  function paintAi() {
    const v = state.aiView, st = aiStatus(v);
    const el = document.getElementById("ai-status");
    if (el) { el.textContent = st.text; el.className = `status ${st.ok ? "ok" : "wait"}`; }
    const sim = document.getElementById("ai-sim");
    if (sim) sim.hidden = !!(v && v.status !== "quoted");
    const box = document.getElementById("ai-report");
    if (box && v?.status === "delivered" && !box.querySelector(".ai-report")) {
      box.innerHTML = aiReportHtml(v);
      box.querySelector("#ai-rep-h")?.focus({ preventScroll: true });
      glide(box);
    }
  }

  async function pollAi() {
    const n = state.aiQuote?.nonce;
    if (!n || !location.hash.startsWith("#/ai")) return stopAiPoll();
    try { state.aiView = await postJson("/api/paid-reports/status", { nonce: n }); } catch { return; }
    paintAi();
    if (AI_DONE.includes(state.aiView.status)) {
      stopAiPoll();
      await loadAiBooks();
      const b = document.getElementById("ai-books");
      if (b) b.innerHTML = aiBooksHtml(state.aiBooks);
    }
  }
  function startAiPoll() { stopAiPoll(); aiTimer = setInterval(pollAi, 3000); }

  async function submitAi(ev) {
    ev.preventDefault();
    const f = ev.target, msg = f.querySelector("#ai-msg"), btn = f.querySelector("button.big");
    const pick = String(f.querySelector("#ai-camp")?.value || "");
    const m = /^([a-z0-9-]+):P([0-9]+)$/.exec(pick);  // "slug:P3": a brief of proposal 3
    const campaign = m ? m[1] : pick;
    const lang = f.querySelector("input[name=ai-lang]:checked")?.value || state.lang;
    if (!campaign) { msg.textContent = t("ai_pick_err"); return; }
    btn.disabled = true; msg.textContent = "";
    try {
      state.aiQuote = await postJson("/api/paid-reports/quote", m ? { campaign, lang, proposal: Number(m[2]) } : { campaign, lang });
      state.aiView = null;
    } catch (e) {
      const k = { too_many_pending: "ai_err_pending", daily_cap_reached: "ai_cap_reached", rate_limited: "too_many" }[e.detail];
      msg.textContent = t(k || "load_error"); btn.disabled = false;
      if (e.detail === "daily_cap_reached" && state.aiOffer) state.aiOffer.cap_reached = true;
      return;
    }
    drawAi();
    document.getElementById("ai-pay-h")?.focus({ preventScroll: true });
    startAiPoll();
  }

  async function submitAiFind(ev) {
    ev.preventDefault();
    const raw = document.getElementById("ai-nonce").value;
    const n = String(raw || "").trim().toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
    const msg = document.getElementById("ai-find-msg");
    if (!/^[0-9A-HJKMNP-TV-Z]{10}$/.test(n)) { msg.textContent = t("ai_find_bad"); return; }
    let v;
    try { v = await postJson("/api/paid-reports/status", { nonce: n }); }
    catch (e) { msg.textContent = e.status === 429 ? t("too_many") : t("ai_find_none"); return; }
    state.aiView = v;
    state.aiQuote = state.aiQuote?.nonce === n ? state.aiQuote : null;
    if (v.status === "delivered") {
      const box = document.getElementById("ai-report");
      box.innerHTML = aiReportHtml(v);
      msg.textContent = "";
      box.querySelector("#ai-rep-h")?.focus({ preventScroll: true });
    } else {
      msg.textContent = aiStatus(v).text;
    }
  }

  async function simulateAi(btn) {
    btn.disabled = true;
    try { await postJson("/api/paid-reports/simulate", { nonce: state.aiQuote.nonce }); btn.hidden = true; }
    catch { btn.disabled = false; return; }
    pollAi();
  }

  // theme: data-theme on <html> is set before first paint by theme-init.js; the button flips it and remembers
  const theme = () => document.documentElement.getAttribute?.("data-theme") === "light" ? "light" : "dark";
  const knotSrc = () => (theme() === "light" ? "knot-light.webp" : "knot.webp");
  function applyTheme() {
    const btn = document.getElementById("theme-toggle");
    if (btn) btn.setAttribute("aria-label", t(theme() === "light" ? "theme_to_dark" : "theme_to_light"));
    document.querySelectorAll(".knot img").forEach((img) => img.getAttribute("src") !== knotSrc() && img.setAttribute("src", knotSrc()));
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme() === "light" ? "#F6F1E7" : "#000000");
  }
  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    const next = theme() === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("aq-theme", next); } catch { /* private mode: the choice lasts until reload */ }
    applyTheme();
  });

  function applyChrome() {
    document.documentElement.lang = state.lang;
    const demo = document.getElementById("demo-banner");
    if (demo) {  // the public demo (and its frozen snapshot) says so first; the mock chain has its own line
      // a replay of the recorded testnet run says so before anything else: it is not a live chain
      const pub = state.meta.replay ? "replay_banner" : state.meta.snapshot ? "snapshot_banner" : state.meta.public_demo && state.meta.chain !== "mock" ? "public_demo_banner" : "demo_banner";
      demo.dataset.i18n = pub;
      demo.hidden = !(state.meta.public_demo || state.meta.snapshot || state.meta.chain === "mock");
    }
    document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
    document.querySelectorAll("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
    applyTheme();
    showHealth();
    showOffline();
    const tipEl = document.getElementById("p-tip");
    if (tipEl && state.health?.tip_height) tipEl.textContent = num(state.health.tip_height);
  }

  // sync health (core/health.py): say so when the numbers may be an old picture of the chain
  function showHealth() {
    const el = document.getElementById("sync-banner");
    const h = state.health;
    if (!el) return;
    if (!h || h.status === "ok" || !["down", "stale_tip", "starting"].includes(h.status)) { el.hidden = true; return; }
    const secs = h.status === "stale_tip" ? h.seconds_since_tip_moved : h.seconds_since_ok;
    el.textContent = t(`health_${h.status}`, { min: num(Math.max(1, Math.round((secs || 0) / 60))), h: num(h.tip_height ?? 0) });
    el.hidden = false;
  }
  async function checkHealth() {
    try { state.health = (await api("/api/health")).health; } catch { return; }  // the page itself is the API: nothing to add
    showHealth();
  }

  // opened from "Find my donation": show that code's receipt right away
  async function autoReceipt() {
    const f = document.getElementById("rc-form");
    if (f && state.receiptCode && !state.receipt) f.requestSubmit ? f.requestSubmit() : submitReceipt({ preventDefault() {}, target: f });
  }

  // on phones the language buttons fold into one: tapping the current one opens the short list
  const langsBox = document.querySelector(".langs");
  const phone = matchMedia("(max-width: 480px)");
  const setLangsOpen = (open) => {
    langsBox.classList.toggle("open", open);
    langsBox.querySelector("[aria-pressed=true]")?.setAttribute("aria-expanded", String(open));
  };
  document.addEventListener("click", (ev) => { if (!ev.target.closest(".langs")) setLangsOpen(false); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") setLangsOpen(false); });
  langsBox.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-lang]");
    if (b && phone.matches && b.dataset.lang === state.lang) { setLangsOpen(!langsBox.classList.contains("open")); return; }
    setLangsOpen(false);
    if (!b || b.dataset.lang === state.lang) return;
    state.lang = b.dataset.lang;
    localStorage.setItem("aq-lang", state.lang);
    applyChrome();
    route();
  });

  // links from the Telegram bot: #/c/<slug>/donate and #/c/<slug>/vote/<pid>. The vote key is made and
  // used here, in the browser; the bot only hands out the link (docs/SECURITY_REVIEW.md, R-01).
  function deepLink(what, pid) {
    if (what === "donate") {
      const box = document.getElementById("donate");
      box?.scrollIntoView({ block: "start" });
      box?.querySelector("input[name=amt]:checked, input")?.focus({ preventScroll: true });
    } else if (what === "vote" && pid) {
      if (!(state.camp?.proposals || []).some((r) => Number(r.proposal.id) === pid)) {
        main.insertAdjacentHTML("afterbegin", `<p class="flag" role="status">${t("no_proposal")} <a href="#/c/${esc(state.camp.campaign.slug)}">${t("all_props")}</a></p>`);
        return;
      }
      const open = (state.camp?.proposals || []).some((r) => Number(r.proposal.id) === pid && r.status === "open");
      if (open && !(state.vote && state.vote.pid === pid)) { state.vote = { pid, stage: "key" }; refreshProp(pid); }
      gotoProp(pid);
    }
  }

  // ------------------------------------------------------------ #/zcg: Zcash Community Grants read by this fund's rules
  // Data: /api/zcg (tools/zcg_replay.py page_json on docs/zcg_replay/grants.json; frozen in the static snapshot).
  // Every string from the data is escaped; links are kept only if they are plain https URLs.
  const ZCG_FLAGS = ["milestone_overdue", "paid_without_report", "early_decision", "model_fit"];
  const ZCG_STATUS = ["Open", "Completed", "Cancelled"];
  const ZCG_COLS = [["approved", "zcg_c_approved"], ["project", "zcg_c_project"], ["status", "zcg_f_status"],
    ["approved_usd_cents", "zcg_c_usd", 1], ["paid_usd_cents", "zcg_c_paid", 1], ["paid_zec", "zcg_c_zec", 1],
    ["report_posts", "zcg_c_reports", 1], ["decision_days", "zcg_c_days", 1], ["flags", "zcg_c_flags"]];
  const httpsHref = (u) => (typeof u === "string" && /^https:\/\/[^"'<>\s\\]+$/.test(u) ? esc(u) : "");
  const isNum = (v) => typeof v === "number" && isFinite(v);
  const usd = (cents, frac = 0) => (isNum(cents) ? `$${num(cents / 100, frac)}` : t("zcg_unknown"));
  const nOr = (v, frac = 0) => (isNum(v) ? num(v, frac) : t("zcg_unknown"));
  const zcgStatus = (s) => (ZCG_STATUS.includes(s) ? t(`zcg_st_${s}`) : esc(s ?? t("zcg_unknown")));

  function zcgRows() {
    const v = state.zcgView;
    const rows = (state.zcg.grants || []).filter((g) => (!v.status || g.status === v.status) &&
      (!v.flag || (v.flag === "none" ? !(g.flags || []).length : (g.flags || []).includes(v.flag))));
    const key = (g) => (v.sort === "flags" ? (g.flags || []).length : g[v.sort]);
    return rows.sort((a, b) => {
      const x = key(a), y = key(b);
      if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;  // unknown values last, either way
      return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * v.dir;
    });
  }
  function zcgFlags(g) {
    const fl = (g.flags || []).filter((f) => ZCG_FLAGS.includes(f));
    if (!fl.length) return `<span class="hint">—</span>`;
    return fl.map((f) => {
      let more = "";
      if (f === "milestone_overdue") more = (g.overdue || []).map((o) => `${esc(o.milestone)} ${t("zcg_days", { d: nOr(o.days_past) })}`).join(", ");
      if (f === "paid_without_report") { const p = g.paid_without_report || []; more = p.length <= 4 ? p.map(esc).join(", ") : t("zcg_n_ms", { n: num(p.length) }); }
      return `<span class="zcg-fl zcg-fl-${f}">${t(`zcg_fl_${f}`)}${more ? `<span class="hint"> ${more}</span>` : ""}</span>`;
    }).join("");
  }
  function zcgRow(g) {
    const href = httpsHref(g.forum_url);
    const name = href ? `<a href="${href}" target="_blank" rel="noopener noreferrer">${esc(g.project)}<span aria-hidden="true"> ↗</span></a>` : esc(g.project);
    return `<tr><td class="num">${esc(g.approved ?? "")}</td><th scope="row" class="zcg-name">${name}</th><td>${zcgStatus(g.status)}</td>
      <td class="num">${usd(g.approved_usd_cents)}</td><td class="num">${usd(g.paid_usd_cents)} <span class="hint">(${nOr(g.paid_milestones)}/${nOr(g.milestones)})</span></td>
      <td class="num">${nOr(g.paid_zec, 2)}</td><td class="num">${nOr(g.report_posts)}</td><td class="num">${nOr(g.decision_days)}</td><td>${zcgFlags(g)}</td></tr>`;
  }
  function zcgBody() {
    const rows = zcgRows(), all = (state.zcg.grants || []).length;
    const body = document.getElementById("zcg-body"), count = document.getElementById("zcg-count");
    if (body) body.innerHTML = rows.map(zcgRow).join("") || `<tr><td colspan="${ZCG_COLS.length}" class="empty">${t("zcg_none")}</td></tr>`;
    if (count) count.textContent = t("zcg_shown", { n: num(rows.length), t: num(all) });
    main.querySelectorAll("th[data-zcg-col]").forEach((th) => {
      th.setAttribute("aria-sort", th.dataset.zcgCol === state.zcgView.sort ? (state.zcgView.dir > 0 ? "ascending" : "descending") : "none");
    });
  }

  async function renderZcg() {
    setTitle(t("zcg_title"));
    if (!state.zcg) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.zcg = await api("/api/zcg"); } catch (e) {
        if (e.status !== 404) return renderError();
        main.innerHTML = `<div class="void"><h1>${t("zcg_title")}</h1><p>${t("zcg_missing")}</p><p class="hint">${t("zcg_repro")}</p></div>`;
        return;
      }
    }
    state.zcgView = state.zcgView || { sort: "approved", dir: 1, status: "", flag: "" };
    const d = state.zcg, s = d.totals || {}, src = d.sources || {}, st = s.status || {}, v = state.zcgView;
    const link = (u, text) => (httpsHref(u) ? `<a href="${httpsHref(u)}" target="_blank" rel="noopener noreferrer">${text}<span aria-hidden="true"> ↗</span></a>` : text);
    const rule = (n, vars) => `<li class="panel zcg-rule"><h3>${t(`zcg_r${n}_t`)}</h3><p>${t(`zcg_r${n}`, vars)}</p><p class="zcg-cav">${t(`zcg_r${n}_c`)}</p></li>`;
    const opt = (val, label, cur) => `<option value="${esc(val)}"${val === cur ? " selected" : ""}>${label}</option>`;
    const head = ZCG_COLS.map(([k, label, numeric]) => `<th scope="col" data-zcg-col="${k}"${numeric ? ' class="num"' : ""}><button type="button" class="zcg-sort" data-zcg-sort="${k}">${t(label)}<span class="zcg-arrow" aria-hidden="true"></span></button></th>`).join("");
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a></nav>
      <h1 class="camp-title">${t("zcg_title")}</h1>
      <p class="audit-lead">${t("zcg_lead")}</p>
      <p class="hint zcg-src">${t("zcg_asof", { d: esc(d.as_of ?? t("zcg_unknown")), b: esc(d.tracker_block_time ?? t("zcg_unknown")) })}
        ${t("zcg_sources")} ${link(src.tracker, t("zcg_src_tracker"))} (${link(src.site, "zcashcommunitygrants.org")}), ${link(src.forum, t("zcg_src_forum"))}, ${link(src.zip_1016, "ZIP 1016")}.</p>
      <section class="panel zcg-read" aria-labelledby="zcg-read-h">
        <h2 id="zcg-read-h">${t("zcg_cav_h")}</h2>
        <ul><li>${t("zcg_cav1")}</li><li>${t("zcg_cav2")}</li><li>${t("zcg_cav3")}</li><li>${t("zcg_cav4")}</li></ul>
      </section>
      <section class="cmp-sec" aria-labelledby="zcg-tot-h">
        <h2 id="zcg-tot-h">${t("zcg_totals_h")}</h2>
        <dl class="zcg-tot">
          <div><dt>${t("zcg_t_grants")}</dt><dd>${nOr(s.grants)} <span class="hint">${t("zcg_t_status", { o: nOr(st.Open || 0), c: nOr(st.Completed || 0), x: nOr(st.Cancelled || 0) })}</span></dd></div>
          <div><dt>${t("zcg_t_approved")}</dt><dd>${usd(s.approved_usd_cents)}</dd></div>
          <div><dt>${t("zcg_t_ms")}</dt><dd>${nOr(s.milestones)} <span class="hint">${t("zcg_t_ms_v", { p: nOr(s.paid_milestones) })}</span></dd></div>
          <div><dt>${t("zcg_t_paid_usd")}</dt><dd>${usd(s.paid_usd_cents)}</dd></div>
          <div><dt>${t("zcg_t_paid_zec")}</dt><dd>${nOr(s.paid_zec, 2)}</dd></div>
          <div><dt>${t("zcg_t_reports")}</dt><dd>${nOr(s.report_posts)} <span class="hint">${t("zcg_t_reports_v", { g: nOr(s.grants_with_reports), t: nOr(s.threads_read) })}</span></dd></div>
        </dl>
      </section>
      <section class="cmp-sec" aria-labelledby="zcg-rules-h">
        <h2 id="zcg-rules-h">${t("zcg_rules_h")}</h2>
        <ul class="zcg-rules">
          ${rule(1, { m: nOr(s.overdue_milestones), g: nOr(s.overdue_grants), u: usd(s.overdue_usd_cents) })}
          ${rule(2, { c: nOr(s.payouts_checked), d: nOr(s.pwr_days), g: nOr(s.pwr_grants) })}
          ${rule(3, { e: nOr(s.early), n: nOr(s.grants), r: nOr(d.review_days), m: nOr(s.decision_median, 1), a: nOr(s.decision_min), b: nOr(s.decision_max) })}
          ${rule(4, { q: nOr(d.quorum_zec), a: nOr(s.size_min_zec, 1), b: nOr(s.size_max_zec, 1), p: usd(d.zec_usd_cents, 2) })}
        </ul>
        <p class="hint">${t("zcg_fit", { g: nOr(s.fit_grants), z: nOr(s.zero_amount_milestones) })}</p>
      </section>
      <section class="cmp-sec" aria-labelledby="zcg-tab-h">
        <h2 id="zcg-tab-h">${t("zcg_table_h")}</h2>
        <div class="zcg-filters">
          <label for="zcg-status">${t("zcg_f_status")}</label>
          <select id="zcg-status">${opt("", t("zcg_any"), v.status)}${ZCG_STATUS.map((x) => opt(x, t(`zcg_st_${x}`), v.status)).join("")}</select>
          <label for="zcg-flag">${t("zcg_f_flag")}</label>
          <select id="zcg-flag">${opt("", t("zcg_any"), v.flag)}${ZCG_FLAGS.map((x) => opt(x, t(`zcg_fl_${x}`), v.flag)).join("")}${opt("none", t("zcg_noflag"), v.flag)}</select>
          <p id="zcg-count" class="hint" role="status" aria-live="polite"></p>
        </div>
        <div class="cmp-wrap" role="region" aria-labelledby="zcg-tab-h" tabindex="0">
          <table class="zcg-table"><caption class="sr-only">${t("zcg_table_h")}</caption>
            <thead><tr>${head}</tr></thead><tbody id="zcg-body"></tbody></table>
        </div>
      </section>
      <p class="hint">${t("zcg_repro")}</p>`;
    zcgBody();
    main.querySelectorAll("[data-zcg-sort]").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.zcgSort;
      state.zcgView.dir = state.zcgView.sort === k ? -state.zcgView.dir : 1;
      state.zcgView.sort = k;
      zcgBody();
    }));
    [["zcg-status", "status"], ["zcg-flag", "flag"]].forEach(([id, k]) => document.getElementById(id)?.addEventListener("change", (ev) => {
      state.zcgView[k] = ev.target.value; zcgBody();
    }));
  }

  // ------------------------------------------------------------ #/club: membership voting and participatory budgeting
  // Data: /api/club (the live testnet round of live run 6: python -m tools club live -> docs/club/live.json, "demo":
  // false; without it the DEMO DATA of python -m tools club page -> docs/club/page.json) and /api/club/demo (always the
  // demo). Both are frozen in the static snapshot. Every number comes from those files; every string is escaped.
  const CL_ST = ["approved", "rejected", "open", "no_votes", "no_quorum"];
  const CL_RES = ["funded", "does_not_fit", "not_approved", "open"];
  const CL_VS = ["counted", "replaced"];
  const clSt = (s) => (CL_ST.includes(s) ? t(`cl_st_${s}`) : esc(s));
  const clRes = (s) => (CL_RES.includes(s) ? t(`cl_r_${s}`) : esc(s));
  const clZec = (z) => (isNum(z) ? zec(z) : t("zcg_unknown"));
  // a transaction of the live round: linked to the explorer the file names (a plain https URL with one {txid})
  const clTx = (d, id) => {
    const s = String(id ?? ""), u = d.explorer;
    if (!/^[0-9a-f]{64}$/.test(s)) return "";
    if (typeof u !== "string" || !/^https:\/\/[a-z0-9.-]+\/[^"'<>\s\\{}]*\{txid\}$/.test(u)) return `<code>${shortTx(s)}</code>`;
    return `<a class="ext" href="${esc(u.replace("{txid}", s))}" target="_blank" rel="noopener noreferrer" title="${t("explorer_hint")}"><code>${shortTx(s)}</code><span aria-hidden="true"> ↗</span></a>`;
  };

  function clAlloc() {
    const d = state.club, heads = state.clubView === "heads";
    const a = (heads ? d.allocation_heads : d.allocation) || { rows: [] };
    const props = Object.fromEntries((d.proposals || []).map((p) => [p.id, p]));
    const rows = (a.rows || []).map((r) => {
      const p = props[r.id] || {};
      const support = heads ? t("cl_heads_v", { y: nOr(r.yes_heads), n: nOr(r.no_heads) }) : t("cl_weight_v", { y: clZec(r.yes_zat), n: clZec(r.no_zat) });
      return `<tr><th scope="row">P${esc(r.id)} ${esc(title(p))}</th><td class="num">${clZec(r.amount_zat)}</td><td>${support}</td>
        <td><span class="cl-res cl-res-${CL_RES.includes(r.result) ? r.result : "x"}">${clRes(r.result)}</span></td><td class="num">${clZec(r.left_zat)}</td></tr>`;
    }).join("");
    const body = document.getElementById("cl-alloc-body");
    if (body) body.innerHTML = rows || `<tr><td colspan="5" class="empty">${t("zcg_none")}</td></tr>`;
    const left = document.getElementById("cl-left");
    if (left) left.innerHTML = t("cl_left", { v: clZec(a.left_zat), f: esc((a.funded || []).map((x) => `P${x}`).join(", ") || "-") });
    main.querySelectorAll("[data-cl-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.clView === state.clubView)));
  }

  async function renderClub() {
    setTitle(t("cl_title"));
    const src = state.clubSrc === "demo" ? "demo" : "main";
    state.clubData = state.clubData || {};
    if (!state.clubData[src]) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.clubData[src] = await api(src === "demo" ? "/api/club/demo" : "/api/club"); } catch (e) {
        if (e.status !== 404) return renderError();
        main.innerHTML = `<div class="void"><h1>${t("cl_title")}</h1><p>${t("cl_missing")}</p><p class="hint">${t("cl_repro")}</p></div>`;
        return;
      }
    }
    state.clubView = state.clubView || "weight";
    const d = state.club = state.clubData[src];
    const live = d.demo === false;
    // the live round is shown first; the demo stays one click away (and the way back, when a live round exists)
    const other = live ? `<button type="button" class="btn ghost" data-cl-src="demo">${t("cl_show_demo")}</button>`
      : (src === "demo" ? `<button type="button" class="btn ghost" data-cl-src="main">${t("cl_show_live")}</button>` : "");
    const label = live
      ? `<p class="cl-live" role="note"><strong>${t("cl_live_label")}</strong> ${t("cl_live", { h: nOr(d.as_of), r: esc(d.run || "") })} ${other}</p>`
      : (d.demo !== false ? `<p class="cl-demo" role="note"><strong>${t("cl_demo_label")}</strong> ${t("cl_demo")} ${other}</p>` : "");
    const payouts = (d.payouts || []).map((po) => {
      const f = po.frost || {};
      const fr = f.ok ? t("cl_frost_ok", { k: nOr((f.signers || []).length), n: nOr(f.n), w: esc((f.signers || []).join(", ")), id: esc(f.auth_id || "") })
        : t("cl_frost_no");
      return `<tr><th scope="row">P${esc(po.proposal)}</th><td class="num">${clZec(po.amount_zat)}</td><td>${clTx(d, po.txid)}</td><td>${fr}</td></tr>`;
    }).join("");
    const names = Object.fromEntries((d.members || []).map((m) => [m.code, m.name]));
    const members = (d.members || []).map((m) => `<tr><th scope="row">${esc(m.name)}</th><td><code>${esc(m.code)}</code></td>
      <td class="num">${m.dues_zat ? clZec(m.dues_zat) : `<span class="hint">${t("cl_unpaid")}</span>`}</td>
      <td class="num">${m.dues_zat ? clZec(m.dues_zat) : "0"}</td><td class="num">${m.dues_zat ? "1" : "0"}</td></tr>`).join("");
    const props = (d.proposals || []).map((p) => {
      const differ = p.status !== p.heads_status;
      return `<tr${differ ? ' class="cl-differ"' : ""}><th scope="row">P${esc(p.id)} ${esc(title(p))}</th><td class="num">${clZec(p.amount_zat)}</td>
        <td>${t("cl_weight_v", { y: clZec(p.yes_zat), n: clZec(p.no_zat) })}<br><b>${clSt(p.status)}</b></td>
        <td>${t("cl_heads_v", { y: nOr(p.yes_heads), n: nOr(p.no_heads) })}<br><b>${clSt(p.heads_status)}</b>${differ ? ` <span class="cl-flag">${t("cl_differ")}</span>` : ""}</td></tr>`;
    }).join("");
    const ballots = (d.ballots || []).map((b) => `<tr><td>P${esc(b.proposal)}</td><th scope="row">${esc(names[b.code] || b.name)}</th><td><code>${esc(b.code)}</code></td>
      <td>${choiceWord(b.choice)}</td><td class="num">${clZec(b.weight_zat)}</td><td>${CL_VS.includes(b.status) ? t(`cl_vs_${b.status}`) : esc(b.status)}${b.txid ? ` ${clTx(d, b.txid)}` : ""}</td></tr>`).join("");
    const a = d.audit || {};
    main.innerHTML = `
      <h1 class="camp-title">${t("cl_title")}</h1>
      ${caModes("pseudo")}
      ${label}
      <p class="audit-lead">${t("cl_lead", { c: esc(title(d.club || {})) })}</p>
      <section class="cmp-sec" aria-labelledby="cl-mem-h">
        <h2 id="cl-mem-h">${t("cl_members_h")}</h2>
        <p class="hint">${t(live ? "cl_members_note_live" : "cl_members_note")}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="cl-mem-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("cl_members_h")}</caption>
            <thead><tr><th scope="col">${t("cl_c_member")}</th><th scope="col">${t("cl_c_code")}</th><th scope="col" class="num">${t("cl_c_dues")}</th><th scope="col" class="num">${t("cl_c_weight")}</th><th scope="col" class="num">${t("cl_c_head")}</th></tr></thead>
            <tbody>${members}</tbody></table>
        </div>
      </section>
      <section class="cmp-sec" aria-labelledby="cl-vote-h">
        <h2 id="cl-vote-h">${t("cl_vote_h")}</h2>
        <p class="hint">${t("cl_vote_note")}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="cl-vote-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("cl_vote_h")}</caption>
            <thead><tr><th scope="col">${t("cl_c_prop")}</th><th scope="col" class="num">${t("cl_c_amount")}</th><th scope="col">${t("cl_c_weighted")}</th><th scope="col">${t("cl_c_heads")}</th></tr></thead>
            <tbody>${props}</tbody></table>
        </div>
      </section>
      <section class="cmp-sec" aria-labelledby="cl-bud-h">
        <h2 id="cl-bud-h">${t("cl_budget_h")}</h2>
        <p>${t("cl_budget", { b: clZec(d.budget_zat), r: clZec(d.raised_zat) })}</p>
        <p class="hint">${t("cl_rule")}</p>
        <div class="cl-views" role="group" aria-label="${t("cl_view_label")}">
          <button type="button" class="btn ghost" data-cl-view="weight" aria-pressed="${state.clubView === "weight"}">${t("cl_view_weight")}</button>
          <button type="button" class="btn ghost" data-cl-view="heads" aria-pressed="${state.clubView === "heads"}">${t("cl_view_heads")}</button>
        </div>
        <div class="cmp-wrap" role="region" aria-labelledby="cl-bud-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("cl_budget_h")}</caption>
            <thead><tr><th scope="col">${t("cl_c_prop")}</th><th scope="col" class="num">${t("cl_c_amount")}</th><th scope="col">${t("cl_c_support")}</th><th scope="col">${t("cl_c_result")}</th><th scope="col" class="num">${t("cl_c_left")}</th></tr></thead>
            <tbody id="cl-alloc-body"></tbody></table>
        </div>
        <p id="cl-left" role="status" aria-live="polite"></p>
      </section>
      <section class="cmp-sec" aria-labelledby="cl-bal-h">
        <h2 id="cl-bal-h">${t("cl_ballots_h")}</h2>
        <div class="cmp-wrap" role="region" aria-labelledby="cl-bal-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("cl_ballots_h")}</caption>
            <thead><tr><th scope="col">${t("cl_c_prop")}</th><th scope="col">${t("cl_c_member")}</th><th scope="col">${t("cl_c_code")}</th><th scope="col">${t("cl_c_choice")}</th><th scope="col" class="num">${t("cl_c_weight")}</th><th scope="col">${t("cl_c_status")}</th></tr></thead>
            <tbody>${ballots}</tbody></table>
        </div>
      </section>
      ${payouts ? `<section class="cmp-sec" aria-labelledby="cl-pay-h">
        <h2 id="cl-pay-h">${t("cl_payouts_h")}</h2>
        <p class="hint">${t("cl_payouts_note")}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="cl-pay-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("cl_payouts_h")}</caption>
            <thead><tr><th scope="col">${t("cl_c_prop")}</th><th scope="col" class="num">${t("cl_c_amount")}</th><th scope="col">${t("cl_c_tx")}</th><th scope="col">${t("cl_c_frost")}</th></tr></thead>
            <tbody>${payouts}</tbody></table>
        </div>
      </section>` : ""}
      <p>${t("cl_audit", { k: nOr(a.passed), n: nOr(a.checks) })}</p>
      <p class="hint">${t(live ? "cl_repro_live" : "cl_repro")}</p>`;
    clAlloc();
    main.querySelectorAll("[data-cl-src]").forEach((b) => b.addEventListener("click", () => { state.clubSrc = b.dataset.clSrc; renderClub(); }));
    main.querySelectorAll("[data-cl-view]").forEach((b) => b.addEventListener("click", () => { state.clubView = b.dataset.clView; clAlloc(); }));
  }


  // ------------------------------------------------------------ #/club/anon: the anonymous mode (blind-signed tokens)
  // Data: /api/club/anon (python -m tools anonvote page -> docs/club/anon.json, from the testnet export of the round;
  // frozen in the static snapshot). No member code is in a ballot; every string is escaped.
  const CA_ST = ["counted", "double_vote", "conflict", "token_reused", "bad_signature", "too_early", "late", "unknown_round", "wrong_proposal", "malformed"];
  const CA_PST = ["approved", "rejected", "open", "no_votes", "not_anchored", "flagged"];
  function caModes(cur) {
    const b = (m, href) => `<a class="btn ghost" href="${href}" aria-current="${cur === m ? "page" : "false"}">${t(`ca_mode_${m}`)}</a>`;
    return `<div class="cl-views" role="group" aria-label="${t("ca_mode_label")}">${b("pseudo", "#/club")}${b("anon", "#/club/anon")}</div>
      <p class="hint">${t(cur === "anon" ? "ca_mode_note_anon" : "ca_mode_note_pseudo")}</p>`;
  }

  async function renderClubAnon() {
    setTitle(t("ca_title"));
    if (!state.clubAnon) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.clubAnon = await api("/api/club/anon"); } catch (e) {
        if (e.status !== 404) return renderError();
        main.innerHTML = `<div class="void"><h1>${t("ca_title")}</h1>${caModes("anon")}<p>${t("ca_missing")}</p></div>`;
        return;
      }
    }
    const d = state.clubAnon, rounds = d.rounds || [];
    const props = rounds.map((r) => (r.proposals || []).map((p) => `<tr><td>R${esc(r.round)}</td><th scope="row">P${esc(p.id)} ${esc(title(p))}</th>
      <td class="num">${nOr(p.yes)}</td><td class="num">${nOr(p.no)}</td><td class="num">${nOr(p.abstain)}</td>
      <td><b>${CA_PST.includes(p.status) ? t(`ca_p_${p.status}`) : esc(p.status)}</b>${p.pinned ? ` <span class="hint">${t("ca_pinned")}</span>` : ""}</td></tr>`).join("")).join("");
    const roundsText = rounds.map((r) => `<p><b>R${esc(r.round)}</b>: ${t("ca_round", { v: esc(d.variant || ""), b: nOr(d.key_bits), k: esc(String(r.key_id || "").slice(0, 16)), m: nOr(r.members_issued), n: nOr(r.tokens_issued), h: nOr((r.votes_from || 0) + 1) })}
      ${t("ca_counted", { c: nOr(r.counted), n: nOr(r.tokens_issued) })}</p>`).join("");
    const ballots = (d.ballots || []).slice().sort((a, b) => (a.height - b.height) || String(a.txid).localeCompare(String(b.txid))).map((b) => `<tr>
      <td>${b.round != null ? `R${esc(b.round)}` : "-"}</td><td class="num">${nOr(b.height)}</td><td>${b.choice ? choiceWord(b.choice) : "-"}</td>
      <td><span class="cl-res cl-res-${b.status === "counted" ? "funded" : "not_approved"}">${CA_ST.includes(b.status) ? t(`ca_s_${b.status}`) : esc(b.status)}</span></td>
      <td>${b.nullifier ? `<code>${esc(String(b.nullifier).slice(0, 12))}…</code>` : "-"}</td><td>${clTx(d, b.txid)}</td></tr>`).join("");
    const rej = Object.entries(d.rejected || {}).filter(([, v]) => v > 0).map(([k, v]) => `${CA_ST.includes(k) ? t(`ca_s_${k}`) : esc(k)}: ${nOr(v)}`).join(", ");
    main.innerHTML = `
      <h1 class="camp-title">${t("ca_title")}</h1>
      ${caModes("anon")}
      <p class="cl-live" role="note"><strong>${t("cl_live_label")}</strong> ${t("ca_live", { h: nOr(d.as_of) })}</p>
      <p class="audit-lead">${t("ca_lead")}</p>
      <section class="cmp-sec" aria-labelledby="ca-round-h">
        <h2 id="ca-round-h">${t("ca_round_h")}</h2>
        ${roundsText}
        <p class="hint">${t("ca_issue_note")}</p>
      </section>
      <section class="cmp-sec" aria-labelledby="ca-res-h">
        <h2 id="ca-res-h">${t("ca_result_h")}</h2>
        <div class="cmp-wrap" role="region" aria-labelledby="ca-res-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("ca_result_h")}</caption>
            <thead><tr><th scope="col">${t("ca_c_round")}</th><th scope="col">${t("cl_c_prop")}</th><th scope="col" class="num">${t("yes")}</th><th scope="col" class="num">${t("no")}</th><th scope="col" class="num">${t("abstain")}</th><th scope="col">${t("cl_c_result")}</th></tr></thead>
            <tbody>${props}</tbody></table>
        </div>
        <p>${rej ? t("ca_rejected", { r: rej }) : ""}</p>
      </section>
      <section class="cmp-sec" aria-labelledby="ca-bal-h">
        <h2 id="ca-bal-h">${t("ca_ballots_h")}</h2>
        <p class="hint">${t("ca_ballots_note")}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="ca-bal-h" tabindex="0">
          <table class="cl-table"><caption class="sr-only">${t("ca_ballots_h")}</caption>
            <thead><tr><th scope="col">${t("ca_c_round")}</th><th scope="col" class="num">${t("ca_c_height")}</th><th scope="col">${t("cl_c_choice")}</th><th scope="col">${t("cl_c_status")}</th><th scope="col">${t("ca_c_null")}</th><th scope="col">${t("cl_c_tx")}</th></tr></thead>
            <tbody>${ballots}</tbody></table>
        </div>
      </section>
      <section class="cmp-sec" aria-labelledby="ca-lim-h">
        <h2 id="ca-lim-h">${t("ca_limits_h")}</h2>
        <p>${t("ca_limits")}</p>
      </section>
      <p class="hint">${t("ca_repro")}</p>`;
  }

  // ------------------------------------------------------------ #/books: the paid AI service's own accounts
  // Data: /api/paid-reports/ledger (python -m tools paidreport books --json --public; frozen in the static
  // snapshot from docs/runs/paid-report-books.public.json). No nonce, campaign or text is in it; every string
  // is escaped anyway, and a txid becomes a link only if it is 64 hex characters.
  const BK_PRODUCTS = ["report", "brief", "zcg"];
  const BK_NETS = { test: "testnet", main: "mainnet" };
  // the explorer per network comes with the data (core/explorer.py); used only as a plain https URL with one {txid}
  const bkExplorer = (net, src) => { const u = (src || state.books)?.explorer_tx?.[net]; return typeof u === "string" && /^https:\/\/[a-z0-9.-]+\/[^"'<>\s\\{}]*\{txid\}$/.test(u) ? u : ""; };
  const bkNet = (n) => (BK_NETS[n] ? t(`bk_net_${n}`) : esc(n ?? t("zcg_unknown")));
  const bkProduct = (p) => (BK_PRODUCTS.includes(p) ? t(`bk_p_${p}`) : esc(p ?? t("zcg_unknown")));
  const bkCents = (c) => (isNum(c) ? num(c, 4) : t("zcg_unknown"));
  const bkZec = (z, net) => (isNum(z) ? `${zec(z, 8)} ${net === "main" ? "ZEC" : net === "test" ? "TAZ" : ""}`.trim() : t("zcg_unknown"));
  function bkTx(txid, net, src) {
    const s = String(txid ?? "");
    const tpl = bkExplorer(net, src);
    if (!/^[0-9a-f]{64}$/.test(s) || !tpl) return `<code>${esc(s.slice(0, 80))}</code>`;
    return `<a class="ext" href="${esc(tpl.replace("{txid}", s))}" target="_blank" rel="noopener noreferrer" title="${t("explorer_hint")}"><code>${shortTx(s)}</code><span class="sr-only"> ${t("bk_tx_sr", { n: bkNet(net) })}</span><span aria-hidden="true"> ↗</span></a>`;
  }
  const bkStatus = (s) => (["delivered", "repeat_order"].includes(s) ? t(`bk_st_${s}`) : esc(s ?? t("zcg_unknown")));
  const bkSource = (s) => (["model", "model_retry", "template"].includes(s) ? t(`bk_src_${s}`) : "—");
  const bkNets = (rows) => [...new Set(rows.map((r) => r.network))].map(bkNet).join(", ") || "—";
  const bkNet0 = (s) => (isNum(s.net_cents) ? `${s.net_cents < 0 ? "−" : ""}${num(Math.abs(s.net_cents), 4)}` : t("bk_net_price"));
  // coins received, each network apart (testnet TAZ and mainnet ZEC never add up): "0.003 TAZ + 0.001 ZEC"
  function bkRecv(rows) {
    const parts = ["test", "main"].map((n) => [n, rows.filter((r) => r.network === n && isNum(r.received_zat)).reduce((a, r) => a + r.received_zat, 0)])
      .filter(([n, z]) => z > 0 || rows.some((r) => r.network === n));
    return parts.map(([n, z]) => bkZec(z, n)).join(" + ") || bkZec(0, "test");
  }
  const bkEven = (s) => (isNum(s.breakeven_usd_per_zec) ? t("bk_even_v", { p: num(s.breakeven_usd_per_zec, 2) }) : "—");
  // Overpay per order, only as the book recorded it (older orders have no hold on record: "not recorded",
  // never a guess). Released = held − charged: Overpay returns the unused part of the hold.
  const c4 = (v) => Math.round(v * 1e4) / 1e4;
  const bkRec = (c) => (isNum(c) ? num(c, 4) : `<span class="bk-nr">${t("bk_not_rec")}</span>`);
  const bkReleased = (r) => (isNum(r.held_cents) && isNum(r.ai_cost_cents) && r.held_cents >= r.ai_cost_cents ? num(c4(r.held_cents - r.ai_cost_cents), 4) : bkRec(null));
  const bkSigned = (v) => `${v < 0 ? "−" : ""}${num(Math.abs(v), 4)}`;
  // margin of a set of orders against what the buyers paid: testnet coins are worth nothing (margin = −AI cost);
  // mainnet ZEC needs a price (the record's usd_per_zec), else the ZEC price above which it covers its AI
  function bkMargin(rows) {
    const rate = isNum(state.books?.usd_per_zec) && state.books.usd_per_zec > 0 ? state.books.usd_per_zec : null;
    const part = (n) => rows.filter((r) => r.network === n);
    const cost = (rs) => c4(rs.reduce((a, r) => a + (isNum(r.ai_cost_cents) ? r.ai_cost_cents : 0), 0));
    const recv = (rs) => rs.reduce((a, r) => a + (isNum(r.received_zat) ? r.received_zat : 0), 0);
    const out = [];
    const test = part("test"), main = part("main");
    if (test.length) out.push((main.length ? `${t("bk_net_test")}: ` : "") + bkSigned(-cost(test)));
    if (main.length) {
      const z = recv(main) / 1e8, c = cost(main);
      out.push((test.length ? `${t("bk_net_main")}: ` : "") + (rate ? bkSigned(c4(z * rate * 100 - c))
        : z > 0 && c > 0 ? t("bk_margin_even", { p: num(c / 100 / z, 2) }) : t("bk_net_price")));
    }
    return out.join("; ") || "—";
  }
  function bkCalls(r) {
    if (!Array.isArray(r.attempts) || !r.attempts.length) return "";
    const items = r.attempts.map((a, i) => `<li>${t("bk_call", { n: num(i + 1), g: ["passed", "rejected", "failed"].includes(a?.guard) ? t(`bk_g_${a.guard}`) : t("zcg_unknown"), c: bkRec(a?.charged_cents) })}${typeof a?.idempotency_key === "string" && /^[0-9a-f-]{36}$/.test(a.idempotency_key) ? ` <code title="Idempotency-Key">${esc(a.idempotency_key.slice(0, 8))}…</code>` : ""}</li>`).join("");
    return `<details class="bk-calls"><summary>${t("bk_calls_n", { n: num(r.attempts.length) })}</summary><ol>${items}</ol></details>`;
  }

  // Overpay credits from earned ZEC (python -m tools treasury --public): where the balance comes from and the
  // last reload request, only in known shapes; no address, memo or link is in the data or on the page.
  const BK_CR_SRC = ["overpay", "books"], BK_CR_ST = ["unpaid", "paid_verified", "paid_unverified"];
  function bkCredits(c) {
    if (!c || typeof c !== "object") return t("bk_cr_none");
    const src = t(BK_CR_SRC.includes(c.balance_source) ? `bk_cr_src_${c.balance_source}` : "bk_cr_src_none");
    const l = c.last && typeof c.last === "object" ? c.last : null;
    if (!l) return t("bk_cr_line0", { s: src });
    const day = typeof l.day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(l.day) ? l.day : t("zcg_unknown");
    const st = BK_CR_ST.includes(l.status) ? t(`bk_cr_${l.status}`) : t("zcg_unknown");
    const tx = l.status !== "unpaid" && /^[0-9a-f]{64}$/.test(String(l.txid ?? "")) ? ` ${bkTx(l.txid, "main")}` : "";
    return t("bk_cr_line", { s: src, d: esc(day), z: bkZec(l.amount_zat, "main"), st }) + tx;
  }

  async function renderBooks() {
    setTitle(t("bk_title"));
    if (!state.books) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.books = await api("/api/paid-reports/ledger"); } catch (e) {
        if (e.status !== 404) return renderError();
        main.innerHTML = `<div class="void"><h1>${t("bk_title")}</h1><p>${t("bk_missing")}</p><p class="hint">${t("bk_repro")}</p></div>`;
        return;
      }
    }
    const d = state.books, orders = Array.isArray(d.orders) ? d.orders : [], tot = d.totals || {};
    const prods = d.products || {}, days = Array.isArray(d.days) ? d.days : [];
    const cap = isNum(d.daily_cap_cents) ? d.daily_cap_cents : null;
    const mainN = isNum(d.mainnet_orders) ? d.mainnet_orders : 0;
    const byNet = d.by_network || {}, mainS = byNet.main || {};
    const netRows = ["test", "main"].filter((n) => byNet[n]).map((n) => {
      const s = byNet[n] || {};
      return `<tr><th scope="row">${bkNet(n)}</th><td class="num">${nOr(s.orders)}</td><td class="num">${bkZec(s.received_zat, n)}</td>
        <td class="num">${bkCents(s.ai_cost_cents)}</td><td class="num">${nOr(s.template)}</td><td class="num">${bkNet0(s)}</td><td class="num">${bkEven(s)}</td></tr>`;
    }).join("") || `<tr><td colspan="7" class="empty">${t("bk_none")}</td></tr>`;
    const prodRows = BK_PRODUCTS.map((p) => {
      const s = prods[p] || {}, mine = orders.filter((r) => r.product === p);
      return `<tr><th scope="row">${bkProduct(p)}</th><td>${bkNets(mine)}</td><td class="num">${nOr(s.orders)}</td>
        <td class="num">${bkRecv(mine)}</td><td class="num">${bkCents(s.ai_cost_cents)}</td>
        <td class="num">${nOr(s.template)}</td><td class="num">${bkNet0(s)}</td><td class="num">${bkEven(s)}</td></tr>`;
    }).join("");
    const dayRows = days.map((s) => {
      const mine = orders.filter((r) => r.day === s.day);
      const capCell = cap == null ? "—" : t(isNum(s.ai_cost_cents) && s.ai_cost_cents <= cap ? "bk_cap_under" : "bk_cap_over", { c: num(cap, 2) });
      return `<tr><th scope="row">${esc(s.day)}</th><td>${bkNets(mine)}</td><td class="num">${nOr(s.orders)}</td>
        <td class="num">${bkRecv(mine)}</td><td class="num">${bkCents(s.ai_cost_cents)}</td><td>${capCell}</td></tr>`;
    }).join("") || `<tr><td colspan="6" class="empty">${t("bk_none")}</td></tr>`;
    const orderRow = (r) => {
      const txs = (Array.isArray(r.txids) ? r.txids : []).map((x) => bkTx(x, r.network)).join("<br>") || `<span class="hint">${t("bk_no_tx")}</span>`;
      const at = r.paid_at && !isNaN(toDate(r.paid_at)) ? `${esc(r.day)} ${esc(String(r.paid_at).slice(11, 16))} UTC` : esc(r.day ?? t("zcg_unknown"));
      return `<tr><td>${at}</td><th scope="row">${bkProduct(r.product)}</th><td>${bkNet(r.network)}</td><td class="bk-tx">${txs}</td>
        <td class="num">${bkZec(r.received_zat, r.network)}</td><td class="num">${bkRec(r.held_cents)}</td><td class="num">${bkCents(r.ai_cost_cents)}</td>
        <td class="num">${bkReleased(r)}</td><td class="num bk-m">${bkMargin([r])}</td><td>${bkSource(r.source)}${r.reused === true ? ` <span class="bk-reused">${t("bk_reused")}</span>` : ""}${bkCalls(r)}</td><td>${bkStatus(r.status)}</td></tr>`;
    };
    // each UTC day's orders, then that day's total: orders, coins received, AI spend, margin, template fallbacks
    const dayKeys = [...new Set(orders.map((r) => String(r.day ?? "")))];
    const orderRows = dayKeys.map((k) => {
      const mine = orders.filter((r) => String(r.day ?? "") === k), s = days.find((x) => x.day === k) || {};
      const n = isNum(s.orders) ? s.orders : mine.filter((r) => Array.isArray(r.txids) && r.txids.length).length;
      const fall = isNum(s.template) ? s.template : mine.filter((r) => r.status === "delivered" && r.source === "template").length;
      return mine.map(orderRow).join("") + `<tr class="bk-sum"><th scope="row" colspan="4">${t("bk_sum_day", { d: esc(k || t("zcg_unknown")), n: nOr(n) })}</th>
        <td class="num">${bkRecv(mine)}</td><td class="num">—</td><td class="num">${bkCents(isNum(s.ai_cost_cents) ? s.ai_cost_cents : null)}</td><td class="num">—</td>
        <td class="num bk-m">${bkMargin(mine)}</td><td colspan="2">${t("bk_sum_fallback", { n: nOr(fall) })}</td></tr>`;
    }).join("") || `<tr><td colspan="11" class="empty">${t("bk_none")}</td></tr>`;
    const table = (id, cols, body) => `
        <div class="cmp-wrap" role="region" aria-labelledby="${id}" tabindex="0">
          <table class="bk-table"><caption class="sr-only">${t(id.replace(/-/g, "_"))}</caption>
            <thead><tr>${cols.map(([k, n]) => `<th scope="col"${n ? ' class="num"' : ""}>${t(k)}</th>`).join("")}</tr></thead>
            <tbody>${body}</tbody></table>
        </div>`;
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/ai">${t("ai_title")}</a></nav>
      <h1 class="camp-title">${t("bk_title")}</h1>
      <p class="audit-lead">${t("bk_lead")}</p>
      ${paybackHtml(d.payback) ? `<p class="pb-line" role="note">${paybackHtml(d.payback)}</p>` : ""}
      <section class="panel bk-honest" aria-labelledby="bk-honest-h">
        <h2 id="bk-honest-h">${t("bk_honest_h")}</h2>
        <ul>
          ${orders.some((r) => r.network === "test") ? `<li>${t("bk_testnet_worthless")}</li>` : ""}
          <li>${mainN === 0 ? t("bk_main_zero") : t("bk_main_n", { n: num(mainN), z: bkZec(mainS.received_zat, "main"), c: bkCents(mainS.ai_cost_cents) })}</li>
          <li>${isNum(tot.breakeven_usd_per_zec) ? t("bk_even_line", { p: num(tot.breakeven_usd_per_zec, 2) }) : t("bk_even_none")}</li>
          <li>${cap == null ? t("bk_cap_none") : t("bk_cap_line", { c: num(cap, 2) })}</li>
          <li class="bk-credits">${bkCredits(d.credits)}</li>
        </ul>
      </section>
      <section class="cmp-sec" aria-labelledby="bk-tot-h">
        <h2 id="bk-tot-h">${t("bk_tot_h")}</h2>
        ${table("bk-tot-h", [["bk_c_net_label"], ["bk_c_orders", 1], ["bk_c_received", 1], ["bk_c_cost", 1], ["bk_c_template", 1], ["bk_c_net", 1], ["bk_c_even", 1]], netRows)}
        <p class="hint">${t("bk_t_model", { n: nOr(tot.model_orders) })}</p>
      </section>
      <section class="cmp-sec" aria-labelledby="bk-prod-h">
        <h2 id="bk-prod-h">${t("bk_prod_h")}</h2>
        ${table("bk-prod-h", [["bk_c_product"], ["bk_c_net_label"], ["bk_c_orders", 1], ["bk_c_received", 1], ["bk_c_cost", 1], ["bk_c_template", 1], ["bk_c_net", 1], ["bk_c_even", 1]], prodRows)}
      </section>
      <section class="cmp-sec" aria-labelledby="bk-day-h">
        <h2 id="bk-day-h">${t("bk_day_h")}</h2>
        ${table("bk-day-h", [["bk_c_day"], ["bk_c_net_label"], ["bk_c_orders", 1], ["bk_c_received", 1], ["bk_c_cost", 1], ["bk_c_cap"]], dayRows)}
      </section>
      <section class="cmp-sec" aria-labelledby="bk-ord-h">
        <h2 id="bk-ord-h">${t("bk_ord_h")}</h2>
        <p class="hint">${t("bk_ord_lead")}</p>
        ${table("bk-ord-h", [["bk_c_when"], ["bk_c_product"], ["bk_c_net_label"], ["bk_c_tx"], ["bk_c_received", 1], ["bk_c_held", 1], ["bk_c_charged", 1], ["bk_c_released", 1], ["bk_c_margin", 1], ["bk_c_source"], ["bk_c_status"]], orderRows)}
        <p class="hint">${t("bk_tx_note")}</p>
      </section>
      <p class="hint">${t("bk_repro")}</p>`;
  }

  // ------------------------------------------------------------ #/mine: my donation, checked here from public data
  // The page loads the same public ledgers every visitor loads (/api/campaigns and each /api/campaigns/<slug>,
  // or the frozen snapshot) BEFORE anything is typed, then searches them in this browser (web/mine.js). The
  // code and the txid are never put in a request, a URL, the history or storage. The seal is the last period
  // the fund sealed with Mör (testnet: linked to the explorer only when this page runs on testnet) (docs/seals/<period>/manifest.json; tests/test_mine_page.py keeps them equal).
  const MINE_SEAL = { period: "2026-Q4", root: "48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662",
    txid: "85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d", block: 4762782, leaves: 7, network: "test" };
  async function loadMine() {
    const list = await api("/api/campaigns");
    const camps = [];
    for (const x of (Array.isArray(list) ? list : []).filter((y) => typeof y?.campaign?.slug === "string")) {
      // one after another, as the campaign page does: same requests for every visitor, light on the server
      const c = await api(`/api/campaigns/${encodeURIComponent(x.campaign.slug)}`).catch(() => null);
      if (c) camps.push(c);
    }
    state.mine = { camps, at: Date.now() };
  }
  const mnBlock = (b) => (isNum(b) ? t("pt_block", { b: num(b) }) : t("pending"));
  const mnTx = (txid) => (/^[0-9a-f]{64}$/.test(String(txid ?? "")) ? `<code title="${esc(txid)}">${shortTx(txid)}</code>${exLink(txid)}` : `<code>${esc(String(txid ?? "").slice(0, 80))}</code>`);
  const mnCamp = (c) => `<a href="#/c/${esc(c.slug)}">${esc(title(c))}</a>`;
  const mnPct = (p) => (isNum(p) ? `${num(p, p < 1 ? 2 : 1)}%` : "");
  function mineCampHtml(x) {
    const c = x.campaign, m = x.money;
    const gifts = x.gifts.map((g) => `<tr><td data-l="${t("col_amount")}"><b>${zec(g.amount_zat, 8)}</b> ZEC</td>
        <td data-l="${t("mn_col_block")}">${mnBlock(g.block)}</td><td data-l="${t("tx")}">${mnTx(g.txid)}</td></tr>`).join("");
    const votes = x.votes.map((v) => {
      const id = Number(v.proposal.id), ok = v.status === "counted";
      const why = !ok ? v.status : (v.capped_from_zat ? "capped" : "");
      return `<li class="${ok ? "" : "warn"}"><b>P${Number.isSafeInteger(id) ? id : "?"}</b> ${esc(v.proposal[`title_${state.lang}`] || v.proposal.title_en || "")}
        · ${choiceWord(v.choice)} · ${t("mv_level", { n: num(isNum(v.level) ? v.level : 0) })} · <b>${t(ok ? "mv_counted" : "mv_not_counted")}</b>${ok && isNum(v.weight_zat) && v.weight_zat ? ` ${zec(v.weight_zat)} ZEC` : ""}
        ${why ? `<span class="hint">${t("mv_why_" + why)}</span>` : ""}
        <span class="mn-ref">${mnBlock(v.block)} · ${mnTx(v.txid)}</span></li>`;
    }).join("");
    const other = x.other.map((o) => `<li>${o.tag ? `<code>${esc(o.tag)}</code>` : esc(o.kind || "")}${/REVEAL/.test(o.tag) ? ` · ${t("mn_reveal")}` : ""}
        <span class="mn-ref">${mnBlock(o.block)} · ${mnTx(o.txid)}</span></li>`).join("");
    const spends = m.spends.map((s) => `<tr><td data-l="${t("mn_col_spend")}">${s.proposal ? `<b>P${s.proposal}</b> ` : ""}${noteHtml(s.note)}<span class="mn-ref">${mnBlock(s.block)} · ${mnTx(s.txid)}</span></td>
        <td data-l="${t("col_amount")}">${zec(s.amount_zat)} ZEC</td>
        <td data-l="${t("mn_col_share")}"><b>≈ ${zec(s.share_zat, 8)} ZEC</b> <span class="hint">(${mnPct(s.pct)})</span></td></tr>`).join("");
    return `<section class="panel mn-camp" aria-labelledby="mn-c-${esc(c.slug)}">
      <h3 id="mn-c-${esc(c.slug)}">${mnCamp(c)}</h3>
      ${gifts ? `<div class="cmp-wrap" role="region" aria-label="${t("mn_gifts_h")}" tabindex="0"><table class="bk-table mn-table"><caption>${t("mn_gifts_h")}</caption>
        <thead><tr><th scope="col">${t("col_amount")}</th><th scope="col">${t("mn_col_block")}</th><th scope="col">${t("tx")}</th></tr></thead><tbody>${gifts}</tbody></table></div>` : `<p class="hint">${t("mn_no_gifts")}</p>`}
      <h4>${t("mn_votes_h")}</h4>
      ${votes ? `<ul class="mv-list">${votes}</ul>` : `<p class="hint">${t("mv_no_votes")}</p>`}
      ${other ? `<h4>${t("mn_other_h")}</h4><ul class="mv-list">${other}</ul>` : ""}
      <h4>${t("mn_money_h")}</h4>
      ${m.put_zat ? `<p>${t("mn_money_lead", { v: `<b>${zec(m.put_zat, 8)} ZEC</b>` })}</p>
      ${spends ? `<div class="cmp-wrap" role="region" aria-label="${t("mn_money_h")}" tabindex="0"><table class="bk-table mn-table"><caption class="sr-only">${t("mn_money_h")}</caption>
        <thead><tr><th scope="col">${t("mn_col_spend")}</th><th scope="col">${t("col_amount")}</th><th scope="col">${t("mn_col_share")}</th></tr></thead><tbody>${spends}</tbody></table></div>`
        : `<p class="hint">${t("mn_no_spends")}</p>`}
      <p class="mn-left">${t("mn_left", { v: `<b>≈ ${zec(m.left_zat, 8)} ZEC</b>` })}${m.fees_zat ? ` <span class="hint">${t("mn_fees", { v: zec(m.fees_zat, 8) })}</span>` : ""}</p>`
        : `<p class="hint">${t("mn_no_coins")}</p>`}
    </section>`;
  }
  function mineResultHtml(r) {
    if (r.error) return `<p class="msg" role="alert">${t("mn_e_" + r.error)}</p>`;
    const T = r.totals;
    return `<h2 id="mn-res-h" tabindex="-1">${t("mn_res_h", { code: esc(r.code) })}</h2>
      <p class="msg ok">${t("mn_sum", { n: num(T.gifts), v: zec(T.given_zat, 8), c: num(r.camps.length), k: num(T.counted), m: num(T.votes) })}${T.pending_zat ? ` ${t("mn_sum_pending", { v: zec(T.pending_zat, 8) })}` : ""}</p>
      <p class="mn-est"><b>${t("mn_est_k")}</b> ${t("mn_est")}</p>
      ${r.camps.map(mineCampHtml).join("")}
      <p class="hint">${t("mv_local")}</p>`;
  }
  function mineSealHtml() {
    const s = MINE_SEAL;
    return `<section class="panel mn-seal" aria-labelledby="mn-seal-h">
      <h2 id="mn-seal-h">${t("mn_seal_h")}</h2>
      <p>${t("mn_seal", { p: esc(s.period), n: num(s.leaves) })}</p>
      <p class="pt-refs">${state.meta.network === "testnet" && exLink(s.txid) ? `<code title="${esc(s.txid)}">${shortTx(s.txid)}</code>${exLink(s.txid)}` : `<code title="${esc(s.txid)}">${shortTx(s.txid)}</code>`} <span class="pt-chip">${t("pt_block", { b: num(s.block) })}</span> <span class="hint">${t("mn_seal_root")} <code title="${esc(s.root)}">${esc(s.root.slice(0, 16))}…</code></span></p>
      <p class="hint">${t("mn_seal_note")} <code>python -m tools seal --verify</code></p>
    </section>`;
  }
  async function renderMine() {
    setTitle(t("mn_title"));
    const form = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/audit">${t("audit_title")}</a></nav>
      <h1 class="camp-title">${t("mn_title")}</h1>
      <p class="audit-lead">${t("mn_lead")}</p>
      <form id="mine-form" class="panel find mn-form" autocomplete="off" aria-describedby="mn-priv-short">
        <label for="mn-code">${t("mn_code")}</label>
        <input id="mn-code" name="mn-code" maxlength="24" spellcheck="false" autocapitalize="characters" autocomplete="off" placeholder="A1B2C3D4" inputmode="text">
        <label for="mn-txid">${t("mn_txid")} <span class="hint">${t("mn_optional")}</span></label>
        <input id="mn-txid" name="mn-txid" maxlength="80" spellcheck="false" autocapitalize="off" autocomplete="off" placeholder="${t("mn_txid_ph")}">
        <p class="hint" id="mn-priv-short">${t("mn_priv_short")}</p>
        <div class="row"><button class="btn">${t("mn_btn")}</button> <button type="button" class="btn ghost" data-mine-clear>${t("mn_clear")}</button></div>
      </form>
      <div id="mn-out" class="mn-out" aria-live="polite"></div>`;
    const privacy = `
      <section class="panel mn-priv" aria-labelledby="mn-priv-h">
        <h2 id="mn-priv-h">${t("mn_priv_h")}</h2>
        <h3>${t("mn_priv_here_h")}</h3><ul><li>${t("mn_priv_here_1")}</li><li>${t("mn_priv_here_2")}</li><li>${t("mn_priv_here_3")}</li></ul>
        <h3>${t("mn_priv_vk_h")}</h3><ul><li>${t("mn_priv_vk_1")}</li><li>${t("mn_priv_vk_2")}</li><li>${t("mn_priv_vk_3")}</li></ul>
        <p class="hint">${t("mn_priv_vs")}</p>
      </section>`;
    if (!state.mine) {
      main.innerHTML = form.replace(`<div id="mn-out" class="mn-out" aria-live="polite"></div>`, `<p class="loading">…</p>`);
      try { await loadMine(); } catch { return renderError(); }
      if (location.hash !== "#/mine") return;
    }
    main.innerHTML = form + mineSealHtml() + privacy;
  }
  function submitMine(ev) {
    ev.preventDefault();
    const ci = document.getElementById("mn-code"), ti = document.getElementById("mn-txid"), out = document.getElementById("mn-out");
    if (!out || !state.mine) return;
    if (looksLikeKey(ci.value)) { ci.value = ""; out.innerHTML = `<p class="msg" role="alert">${t("mv_is_key")}</p>`; return; }
    const code = ci.value.trim() ? normCode(ci.value) : "";
    if (code && !looksLikeCode(code)) { out.innerHTML = `<p class="msg" role="alert">${esc(codeError(ci.value))}</p>`; return; }
    if (!code && !ti.value.trim()) { out.innerHTML = `<p class="msg" role="alert">${t("mn_e_empty")}</p>`; return; }
    out.innerHTML = mineResultHtml(window.AQMine.compute(code, ti.value, state.mine.camps));
    document.getElementById("mn-res-h")?.focus?.();
  }

  // ------------------------------------------------------------ #/path: one donation through the five tools
  // Data: /api/path (python -m tools path --json, frozen in the static snapshot by tools/snapshot.py path_page;
  // the API does not serve it). Every string is escaped; a txid is a link only if it is 64 hex characters, a
  // file only if it is a plain repository path under docs/, a repository only if it is owner/name (its host is
  // taken from repo_url: the page itself holds no external URL).
  const PT_STATUS = ["PASS", "FAIL", "SKIP", "SEPARATE"];
  const PT_KEYS = ["link", "wallet", "name", "fund", "seal"];
  const ptRepo = (d) => (typeof d?.repo_url === "string" && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(d.repo_url) ? d.repo_url : "");
  const ptFile = (d, f) => {
    const s = String(f ?? ""), base = ptRepo(d);
    if (!base || !/^docs\/[A-Za-z0-9_./-]+$/.test(s) || s.includes("..")) return `<code>${esc(s.slice(0, 120))}</code>`;
    return `<a class="ext pt-file" href="${esc(`${base}/blob/main/${s}`)}" target="_blank" rel="noopener noreferrer"><code>${esc(s)}</code><span aria-hidden="true"> ↗</span></a>`;
  };
  const ptBadge = (s) => {
    const k = PT_STATUS.includes(s) ? s : "unknown";
    return `<span class="pt-badge pt-b-${k.toLowerCase()}">${k === "SEPARATE" ? t("pt_separate") : k === "unknown" ? esc(String(s ?? "?").slice(0, 20)) : k}</span>`;
  };
  function ptLine(d, l) {
    const st = PT_STATUS.includes(l?.status) ? l.status : "";
    const tx = (Array.isArray(l?.txids) ? l.txids : []).map((x) => bkTx(x, "test", d));
    const blocks = (Array.isArray(l?.blocks) ? l.blocks : []).filter(isNum).map((b) => `<span class="pt-chip">${t("pt_block", { b: esc(String(b)) })}</span>`);
    const files = (Array.isArray(l?.files) ? l.files : []).map((f) => ptFile(d, f));
    const refs = [...tx, ...blocks, ...files];
    return `<li class="pt-ev${st ? ` pt-ev-${st.toLowerCase()}` : ""}">${st ? `<b class="pt-ev-st">${st}</b> ` : ""}<span lang="en">${esc(l?.text ?? "")}</span>
      ${refs.length ? `<span class="pt-refs">${refs.join(" ")}</span>` : ""}</li>`;
  }
  function ptStep(d, s, i) {
    const key = PT_KEYS.includes(s?.key) ? s.key : null, n = i + 1;
    const sep = s?.status === "SEPARATE";
    const repo = typeof s?.repo === "string" && /^[\w.-]+\/[\w.-]+$/.test(s.repo) ? s.repo : "";
    const lines = Array.isArray(s?.lines) ? s.lines : [];
    const head = key ? t(`pt_${key}_t`) : esc(s?.title ?? "");
    return `<li class="pt-step${sep ? " pt-sep" : ""} pt-st-${PT_STATUS.includes(s?.status) ? s.status.toLowerCase() : "unknown"}" aria-labelledby="pt-s${n}">
      <span class="pt-dot" aria-hidden="true">${n}</span>
      <div class="pt-body">
        <h3 id="pt-s${n}">${head} ${ptBadge(s?.status)}</h3>
        ${key ? `<p class="pt-proves"><span class="pt-k">${t("pt_proves")}</span> ${t(`pt_${key}_p`)}</p>` : ""}
        ${sep ? `<p class="pt-sepnote">${t("pt_sep_note")}${repo && ptRepo(d) ? ` <a class="ext" href="${esc(ptRepo(d).replace(/[^/]+\/[^/]+$/, "") + repo)}" target="_blank" rel="noopener noreferrer"><code>${esc(repo)}</code><span aria-hidden="true"> ↗</span></a>` : repo ? ` <code>${esc(repo)}</code>` : ""}</p>` : ""}
        ${lines.length ? `<ul class="pt-evs" aria-label="${t("pt_ev")}">${lines.map((l) => ptLine(d, l)).join("")}</ul>` : ""}
      </div></li>`;
  }

  async function renderPath() {
    setTitle(t("pt_title"));
    if (!state.path) {
      main.innerHTML = `<p class="loading">…</p>`;
      try { state.path = await api("/api/path"); } catch (e) {
        if (e.status !== 404) return renderError();
        main.innerHTML = `<div class="void"><h1>${t("pt_title")}</h1><p>${t("pt_missing")}</p><p><code>python -m tools path</code></p></div>`;
        return;
      }
    }
    const d = state.path, steps = Array.isArray(d.steps) ? d.steps : [];
    // every mainnet sale from the public books (tools/snapshot.py MAINNET_SALES); an older snapshot has only first_sale
    const sales = (Array.isArray(d.mainnet_sales) ? d.mainnet_sales : [d.first_sale]).filter((x) => x && typeof x === "object");
    const saleItem = (sale, i) => `
        <p>${t(i < 2 ? `pt_sale_${i + 1}` : "pt_sale_n", { s: nOr(sale.delivered_s), c: bkCents(sale.ai_cost_cents) })}</p>
        <p class="pt-refs">${bkTx(sale.txid, "main", d)} ${isNum(sale.block) ? `<span class="pt-chip">${t("pt_block", { b: esc(String(sale.block)) })}</span>` : ""}</p>`;
    const saleHtml = sales.length ? `
      <section class="panel pt-sale" aria-labelledby="pt-sale-h">
        <h2 id="pt-sale-h">${t("pt_sale_h")}</h2>
        <p>${tn("pt_sale_lead", sales.length)}</p>${sales.map(saleItem).join("")}
        <p class="hint">${t("pt_sale_note")} <a href="#/books">${t("bk_link")}</a></p>
      </section>` : "";
    const repo = ptRepo(d);
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/ecosystem">${t("eco_title")}</a></nav>
      <h1 class="camp-title">${t("pt_title")}</h1>
      <p class="audit-lead pt-story">${t("pt_story")}</p>
      <p class="pt-privacy">${t("pt_privacy")}</p>
      ${saleHtml}
      <section class="cmp-sec" aria-labelledby="pt-steps-h">
        <h2 id="pt-steps-h">${t("pt_steps_h")}</h2>
        <p class="hint">${t("pt_sum", { p: nOr(d.passed), f: nOr(d.failed), s: nOr(d.skipped), x: nOr(d.sep) })} ${t("pt_ev_en")}</p>
        <ol class="pt-line">${steps.map((s, i) => ptStep(d, s, i)).join("")}</ol>
      </section>
      <section class="panel pt-check" aria-labelledby="pt-check-h">
        <h2 id="pt-check-h">${t("pt_check_h")}</h2>
        <p><code class="pt-cmd">python -m tools path</code></p>
        <p class="hint">${t("pt_check")}${repo ? ` <a class="ext" href="${esc(`${repo}/blob/main/docs/PATH.md`)}" target="_blank" rel="noopener noreferrer">${t("pt_more")}<span aria-hidden="true"> ↗</span></a>` : ""}</p>
      </section>`;
  }

  // ------------------------------------------------------------ #/ecosystem: the five tools of the path and the formats they share
  // Static: no API call; the full table with test vectors is docs/ECOSYSTEM.md. Every string is escaped; a repository
  // becomes a link only if it is owner/name, a specification only if it is a plain path inside that repository, a
  // card's own link only if it is a hash route of this site.
  const ECO_GH = "https://github.com/";
  const ECO_KEYS = ["zip321", "wallet", "name", "fund", "mor"];
  const ECO_STATUS = ["site", "separate", "sister"];
  /* eco-data */
  const ECO_TOOLS = [
    { key: "zip321", name: "zip321-kit", status: "sister", repo: "waynescript1-ctrl/zip321-kit" },
    { key: "wallet", name: "Unstoppable KZ", status: "separate", repo: "waynescript1-ctrl/unstoppable-kazakhstan" },
    { key: "name", name: "Zingo × ZNS", status: "separate", repo: "waynescript1-ctrl/zingo-zns-profile" },
    { key: "fund", name: "Ashyq Qor", status: "site", href: "#/path", repo: "waynescript1-ctrl/ashyq-qor" },
    { key: "mor", name: "Mör", status: "sister", repo: "waynescript1-ctrl/mor" },
  ];
  const ECO_FORMATS = [
    { key: "link", shape: "zcash:<address>?amount=…&memo=<base64url>", used: ["zip321", "wallet", "fund"], repo: "waynescript1-ctrl/zip321-kit", spec: "zip321/vectors/zip321-vectors.json" },
    { key: "don", shape: "AQ1|<slug>|<CODE>|<note>", used: ["wallet", "fund"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md" },
    { key: "vote", shape: "AQ1|<slug>|VOTE|P<id>|<CODE>|yes|<level>.<key>", used: ["fund"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md" },
    { key: "deleg", shape: "AQ1|<slug>|DELEG|<CODE>|<CODE>|<level>.<key>", used: ["fund"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md" },
    { key: "review", shape: "AQ1|<slug>|REVIEW|P<id>|<CODE>|approve|<level>.<key>", used: ["fund"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/REVIEW_DRAW.md" },
    { key: "out", shape: "AQ1|<slug>|OUT|P<id>|M<n>|MOR1:<txid>:<sha256> <note>", used: ["fund", "mor"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/SEALED_MILESTONES.md" },
    { key: "paid", shape: "AQ1 RPT <slug> <lang> <nonce> · AQ1 BRF <slug>:P<id> <lang> <nonce> · AQ1 ZCG <lang> <nonce>", used: ["fund"], repo: "waynescript1-ctrl/ashyq-qor", spec: "docs/OVERPAY.md" },
    { key: "export", shape: "ashyq-qor-export/1 {rows, rows_sha256, …}", used: ["fund", "mor"], repo: "waynescript1-ctrl/ashyq-qor", spec: "core/audit.py" },
    { key: "mor1", shape: "MOR1|<sha256>[|S] · MOR1|<root>|B<n> · MOR1|SUPERSEDE|<old>|<new>", used: ["mor", "fund"], repo: "waynescript1-ctrl/mor", spec: "mor/memo.py" },
    { key: "proof", shape: "mor-proof/1 {commitment, path, root, memo, txid, sealed}", used: ["mor", "fund"], repo: "waynescript1-ctrl/mor", spec: "mor/hashing.py" },
  ];
  /* /eco-data */
  const ecoRepo = (r) => (typeof r === "string" && /^[\w.-]+\/[\w.-]+$/.test(r) && !r.includes("..") ? r : "");
  const ecoExt = (href, inner) => `<a class="ext" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${inner}<span aria-hidden="true"> ↗</span></a>`;
  const ecoName = (k) => esc(ECO_TOOLS.find((x) => x.key === k)?.name ?? k);
  function ecoSpec(f) {
    const repo = ecoRepo(f?.repo), s = String(f?.spec ?? "");
    if (!repo || !/^[A-Za-z0-9_][A-Za-z0-9_./-]*$/.test(s) || s.includes("..")) return `<code>${esc(s.slice(0, 120))}</code>`;
    return ecoExt(`${ECO_GH}${repo}/blob/main/${s}`, `<code>${esc(s)}</code>`);
  }
  function ecoCard(x, i) {
    const key = ECO_KEYS.includes(x?.key) ? x.key : null, st = ECO_STATUS.includes(x?.status) ? x.status : null;
    const repo = ecoRepo(x?.repo), own = typeof x?.href === "string" && /^#\/[a-z]+$/.test(x.href) ? x.href : "";
    const links = [own ? `<a class="btn eco-go" href="${own}">${t("eco_open_site")}</a>` : "",
      repo ? ecoExt(`${ECO_GH}${repo}`, `<code>${esc(repo)}</code>`) : ""].filter(Boolean).join(" ");
    return `<li class="eco-card${st ? ` eco-${st}` : ""}" aria-labelledby="eco-t${i + 1}">
      <span class="pt-dot" aria-hidden="true">${i + 1}</span>
      <div class="eco-body">
        <h3 id="eco-t${i + 1}"><span class="eco-name">${esc(x?.name ?? "")}</span> <span class="pt-badge eco-badge eco-b-${st ?? "unknown"}">${st ? t(`eco_st_${st}`) : esc(String(x?.status ?? "?").slice(0, 20))}</span></h3>
        ${key ? `<p class="eco-line">${t(`eco_${key}_l`)}</p><p class="pt-proves"><span class="pt-k">${t("pt_proves")}</span> ${t(`eco_${key}_p`)}</p>` : ""}
        ${links ? `<p class="eco-links">${links}</p>` : ""}
      </div></li>`;
  }
  function renderEcosystem() {
    setTitle(t("eco_title"));
    const rows = ECO_FORMATS.map((f) => `<tr><th scope="row">${/^[a-z0-9]+$/.test(f?.key ?? "") ? t(`eco_f_${f.key}`) : esc(f?.key)}</th>
        <td><code class="eco-shape">${esc(f?.shape ?? "")}</code></td>
        <td data-l="${t("eco_c_used")}">${(Array.isArray(f?.used) ? f.used : []).map(ecoName).join(", ")}</td><td data-l="${t("eco_c_spec")}">${ecoSpec(f)}</td></tr>`).join("");
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/path">${t("pt_title")}</a></nav>
      <h1 class="camp-title">${t("eco_title")}</h1>
      <p class="audit-lead">${t("eco_lead")}</p>
      <p class="pt-privacy">${t("pt_privacy")}</p>
      <section class="cmp-sec" aria-labelledby="eco-cards-h">
        <h2 id="eco-cards-h">${t("eco_cards_h")}</h2>
        <p class="hint">${t("eco_sep_note")}</p>
        <ol class="eco-grid">${ECO_TOOLS.map(ecoCard).join("")}</ol>
      </section>
      <section class="panel eco-flow" aria-labelledby="eco-flow-h">
        <h2 id="eco-flow-h">${t("eco_flow_h")}</h2>
        <p>${t("eco_flow")}</p>
      </section>
      <section class="cmp-sec eco-sec" aria-labelledby="eco-fmt-h">
        <h2 id="eco-fmt-h">${t("eco_fmt_h")}</h2>
        <p class="hint">${t("eco_fmt_lead")}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="eco-fmt-h" tabindex="0">
          <table class="bk-table eco-table"><caption class="sr-only">${t("eco_fmt_h")}</caption>
            <thead><tr><th scope="col">${t("eco_c_fmt")}</th><th scope="col">${t("eco_c_shape")}</th><th scope="col">${t("eco_c_used")}</th><th scope="col">${t("eco_c_spec")}</th></tr></thead>
            <tbody>${rows}</tbody></table>
        </div>
        <p class="hint">${ecoExt(`${ECO_GH}waynescript1-ctrl/ashyq-qor/blob/main/docs/ECOSYSTEM.md`, t("eco_more"))}</p>
      </section>
      <section class="panel pt-check" aria-labelledby="eco-plug-h">
        <h2 id="eco-plug-h">${t("eco_plug_h")}</h2>
        <p>${t("eco_plug")}</p>
      </section>
      <section class="cmp-sec" aria-labelledby="eco-next-h">
        <h2 id="eco-next-h">${t("eco_next_h")}</h2>
        <ul class="eco-next"><li><a href="#/findings">${t("eco_to_findings")}</a></li><li><a href="#/path">${t("eco_to_path")}</a></li><li><a href="#/books">${t("eco_to_books")}</a></li></ul>
      </section>`;
  }

  // ------------------------------------------------------------ #/findings: what the five tools found in Zcash, and what we did
  // Static: the data block below is written by `python -m tools findings` from docs/findings.json (do not edit it by hand).
  // Every string is escaped; a severity, status or project outside the known lists is shown as plain text, and an
  // evidence link (kept as "owner/repo/path", like ECO_TOOLS) becomes a GitHub link only if it has that shape.
  const FD_SEV = ["security", "funds", "privacy", "ux", "spec", "process"];
  const FD_STATUS = ["pr_open", "fixed_fork", "drafted", "documented", "published", "observed"];
  const FD_FIXED = ["pr_open", "fixed_fork"];
  const FD_URL = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(\/[A-Za-z0-9_./#%-]*)?$/;
  const FD = /* findings-data */{"as_of":"2026-12-19","vectors":147,"projects":["zips","unstoppable","zingo","librustzcash","npm","devtool","overpay","zcg"],"findings":[{"id":"S1","project":"zips","severity":"spec","found_by":"zip321","status":"pr_open","top":3,"where":"ZIP 321, the multi-asset example","what":"The second req-asset value of the third valid example is 99 characters (74 bytes) and decodes to 198 800 units, not the 250 000 the text says.","before":"the published example is malformed; a conformance suite built from it fails","after":"corrected value (100 characters, 75 bytes) proposed in zcash/zips#1604; both kept as vectors","evidence":[{"label":"zcash/zips#1604","url":"zcash/zips/pull/1604"},{"label":"zip321-kit FINDINGS F1","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/FINDINGS.md"}]},{"id":"S2","project":"zips","severity":"spec","found_by":"zip321","status":"drafted","where":"ZIP 321 text","what":"The text does not settle a zero transparent amount (amount=0), the case of the scheme and parameter names, or a request with no payment (zcash:?), so parsers legitimately disagree.","before":"parsers disagree on amount-valid-0, scheme-uppercase, key-uppercase, no-payments","after":"each parser's behaviour written down; a clarifying issue drafted, not filed","evidence":[{"label":"CONFORMANCE: open questions","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#open-questions-found-by-the-run"}]},{"id":"U1","project":"unstoppable","severity":"funds","found_by":"zip321","status":"pr_open","top":1,"where":"Unstoppable Wallet Android, AddressUriParser","what":"A link with amount=1%30 is read as 10 ZEC: the query is percent-decoded before it is parsed. A % in a parameter name or the address is accepted too. Found by fuzzing.","before":"zcash:…?amount=1%30 prefills 10 ZEC","after":"refused: the raw query is checked; in our fork and in PR #10080","evidence":[{"label":"PR #10080","url":"horizontalsystems/unstoppable-wallet-android/pull/10080"},{"label":"upstream code (L92-93)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt#L92-L93"},{"label":"zip321-kit FINDINGS F2","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/FINDINGS.md"}]},{"id":"U2","project":"unstoppable","severity":"funds","found_by":"wallet","status":"fixed_fork","where":"Unstoppable Wallet Android, AddressUriParser","what":"An encoded & or = inside a value starts a new parameter, so hidden text replaces the amount. Every scheme is affected, bitcoin: too.","before":"amount=1&message=Thanks%26amount%3D100 prefills 100","after":"prefills 1; UriEncodedSeparatorTest fails on upstream, passes in our fork (27bd44968)","evidence":[{"label":"upstream code (L92-93)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt#L92-L93"},{"label":"fork: UPSTREAM_BUGS row 4","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"},{"label":"fork commit 27bd44968","url":"waynescript1-ctrl/unstoppable-kazakhstan/commit/27bd44968"}]},{"id":"U3","project":"unstoppable","severity":"funds","found_by":"wallet","status":"fixed_fork","where":"Unstoppable Wallet Android, AddressUri","what":"Amounts outside the ZIP 321 grammar are accepted: 1e3 is read as 1000 ZEC; 0.123456789, +1, .5, 5., Arabic-Indic digits and amounts above 21 000 000 pass too.","before":"amount=1e3 prefills 1000 ZEC","after":"refused; ZcashUriAmountTest (5 tests fail on upstream), fork commit 98e685125; PR text drafted","evidence":[{"label":"upstream code (L22)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/entities/AddressUri.kt#L22"},{"label":"fork: UPSTREAM_BUGS row 2","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"},{"label":"fork commit 98e685125","url":"waynescript1-ctrl/unstoppable-kazakhstan/commit/98e685125"}]},{"id":"U4","project":"unstoppable","severity":"funds","found_by":"wallet","status":"pr_open","where":"Unstoppable Wallet Android, AddressUriParser","what":"A repeated parameter is accepted and the last one wins.","before":"amount=1&amount=100 prefills 100","after":"refused; in our fork and in PR #10080","evidence":[{"label":"PR #10080","url":"horizontalsystems/unstoppable-wallet-android/pull/10080"},{"label":"upstream code (L153)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt#L153"},{"label":"fork: UPSTREAM_BUGS row 3","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"}]},{"id":"U5","project":"unstoppable","severity":"funds","found_by":"wallet","status":"pr_open","top":5,"where":"Unstoppable Wallet Android, AddressUri","what":"The ZIP 321 memo of a zcash: link is ignored, so the payment goes out without the reference the payee asked for (a donor code, an order number).","before":"memo field in Send stays empty","after":"memo filled and checked (size, encoding, shielded address only); emulator before/after in PR #10080","evidence":[{"label":"PR #10080 (screenshots)","url":"horizontalsystems/unstoppable-wallet-android/pull/10080"},{"label":"upstream code (L40-41)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/entities/AddressUri.kt#L40-L41"},{"label":"UNSTOPPABLE_FIXES.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/UNSTOPPABLE_FIXES.md"}]},{"id":"U6","project":"unstoppable","severity":"funds","found_by":"wallet","status":"pr_open","where":"Unstoppable Wallet Android, AddressUriParser","what":"Links a wallet must refuse are paid in part: a multi-payment link pays only the first payment, an unknown req- parameter is ignored, and zcash:?address=… gives an empty address.","before":"a two-payment link prefills the first payment only; the second is lost","after":"refused (req-, several payments); zcash:?address=… read; in our fork and in PR #10080","evidence":[{"label":"PR #10080","url":"horizontalsystems/unstoppable-wallet-android/pull/10080"},{"label":"upstream code (L95-104)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit/src/main/java/io/horizontalsystems/walletkit/core/utils/AddressUriParser.kt#L95-L104"},{"label":"fork: UPSTREAM_BUGS row 6","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"}]},{"id":"U7","project":"unstoppable","severity":"ux","found_by":"wallet","status":"fixed_fork","where":"Unstoppable Wallet Android, ZcashTransactionsProvider","what":"Only the first memo of a transaction is kept; if an output without a memo comes first, no memo is shown at all.","before":"a transaction with two memos shows one","after":"every memo kept and shown; ZcashTransactionMemosTest (3 fail on upstream), fork commits 503d8f03e, 3f5fbf6fa; issue drafted","evidence":[{"label":"upstream code (L110)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit-chain-zcash/src/main/java/io/horizontalsystems/walletkit/core/adapters/zcash/ZcashTransactionsProvider.kt#L110"},{"label":"fork: UPSTREAM_BUGS row 1","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"}]},{"id":"U8","project":"unstoppable","severity":"ux","found_by":"wallet","status":"fixed_fork","where":"Unstoppable Wallet Android, birthday height screens","what":"Block Date stops changing past the newest checkpoint bundled with the SDK, and a height beyond the chain tip is never marked as future, so Done stays enabled.","before":"3660000, 3665000 and 3700000 all show Dec 8, 2026; Done enabled","after":"dates move with the height, a future height disables Done; ZcashBlockDateTest, fork commit 3b94ee079","evidence":[{"label":"upstream code (L1024-1028)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit-chain-zcash/src/main/java/io/horizontalsystems/walletkit/core/adapters/zcash/ZcashAdapter.kt#L1024-L1028"},{"label":"fork: UPSTREAM_BUGS row 7","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/docs/UPSTREAM_BUGS.md"}]},{"id":"U9","project":"unstoppable","severity":"privacy","found_by":"wallet","status":"drafted","where":"Unstoppable Wallet Android, ZcashAdapter","what":"The \"ephemeral\" transparent receive address is never rotated (the rotation is commented out with a TODO), so every payment to it is publicly linkable (ZIP 315).","before":"one transparent address reused for every receive","after":"not fixed by us (needs device testing); issue drafted, not filed","evidence":[{"label":"upstream code (L441-449)","url":"horizontalsystems/unstoppable-wallet-android/blob/214feb1d0b71abf4df85f1646c244c1740132b62/walletkit-chain-zcash/src/main/java/io/horizontalsystems/walletkit/core/adapters/zcash/ZcashAdapter.kt#L441-L449"}]},{"id":"U10","project":"unstoppable","severity":"spec","found_by":"zip321","status":"fixed_fork","top":2,"where":"Unstoppable Wallet Android, payment-link parser","what":"17 of the 147 zip321-kit vectors are accepted although a MUST of ZIP 321 forbids them (U1 is 4 of them): zcash://…, no or empty address, address.= / .a / .-1, names 1abc and a_b, raw / and #, a Sprout address.","before":"17 ZIP 321 MUST violations (100/147 agree), measured on our fork before the fix (13327a9)","after":"0 MUST violations in our fork: 127/147 agree, 8 refused on purpose, 11 address-only checks left to the SDK, 1 draft tutest1 mismatch (Zip321ConformanceTest); issue drafted","evidence":[{"label":"CONFORMANCE: Unstoppable","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#unstoppable-wallet-addressuriparser-100147"},{"label":"raw results","url":"waynescript1-ctrl/zip321-kit/blob/main/tools/conformance/results/unstoppable-wallet-addressuriparser.json"},{"label":"fork README: 17 → 0","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/README.md"}]},{"id":"U11","project":"unstoppable","severity":"spec","found_by":"zip321","status":"documented","where":"Unstoppable Wallet Android, payment-link parser","what":"Valid binary (non-UTF-8) memos are refused, and a valueless &flag or an empty && is refused although the grammar allows them.","before":"memo-512, memo-dash-underscore, &flag, && refused","after":"documented; our fork keeps the binary-memo refusal on purpose","evidence":[{"label":"CONFORMANCE: misses a SHOULD","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#misses-a-should--refuses-an-allowed-uri"}]},{"id":"U12","project":"unstoppable","severity":"funds","found_by":"wallet","status":"observed","where":"Unstoppable Wallet Android, Send > address field","what":"Pasting a zcash: link into the address field keeps the address but drops the amount and the memo; scanning the same link works.","before":"seen during the live payments of 19 Dec","after":"evidence pending: a screen recording, and a check whether our fork has it too","evidence":[]},{"id":"Z1","project":"zingo","severity":"funds","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"A request that sets amount twice fills the first amount and shows no error (ZIP 321: no parameter more than once).","before":"amount=1&amount=50 fills 1","after":"\"Duplicate parameter\"; upstreamBugs.unit.test.ts, fork commit a2ca23a","evidence":[{"label":"upstream code (L49)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L49"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z2","project":"zingo","severity":"spec","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"A value with a broken percent escape is dropped and the rest of the request is filled.","before":"amount=%ZZ fills the address, amount empty","after":"\"Didn't understand parameter value\"; fork commit a2ca23a","evidence":[{"label":"upstream code (L49)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L49"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z3","project":"zingo","severity":"spec","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"A memo in standard base64 loses its +: memo=Pj4+ (>>>) fills >> (ZIP 321: parsers MUST NOT accept + / =).","before":"memo=Pj4+ fills \">>\"","after":"refused; fork commit a2ca23a","evidence":[{"label":"upstream code (L134)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L134"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z4","project":"zingo","severity":"ux","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"The memo limit is counted in UTF-16 letters, so a memo one byte over the limit passes and Send then shows 512 / 511.","before":"a 512-byte memo fills, counter 512 / 511","after":"\"Memo too long\"; fork commit a2ca23a","evidence":[{"label":"upstream code (L136)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L136"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z5","project":"zingo","severity":"funds","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI and Send","what":"A memo on a transparent address passes the parser and Send erases it without a message (ZIP 321: the URI is invalid).","before":"address and amount fill, the memo silently disappears","after":"refused with a message; fork commit a2ca23a","evidence":[{"label":"upstream code (L117)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L117"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z6","project":"zingo","severity":"funds","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"amount.01, amount.0, amount.x and amount.10000 are read as the amount of the first payment.","before":"amount.01=5 fills 5","after":"refused; fork commit a2ca23a","evidence":[{"label":"upstream code (L84)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L84"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z7","project":"zingo","severity":"spec","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, parseZcashURI","what":"One payment written with index 1 (address.1, amount.1) is refused as a multi-payment request (ZIP 321: indexes need not be sequential).","before":"\"This request pays several addresses\"","after":"address and amount fill; fork commit a2ca23a","evidence":[{"label":"upstream code (L69)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L69"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z8","project":"zingo","severity":"security","found_by":"name","status":"fixed_fork","top":4,"where":"Zingo Mobile, ZNS name lookup","what":"A ZNS answer with a testnet address, a number or plain text comes back as a found name; for a saved name, the review before a payment puts that value in place of the recipient.","before":"mainnet lookup returns ok with address utest1…","after":"lookup fails unless the answer is an address of the wallet's network; fork commit 1f8d646","evidence":[{"label":"upstream code (L104)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/resolveZnsName.ts#L104"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z9","project":"zingo","severity":"ux","found_by":"name","status":"fixed_fork","where":"Zingo Mobile, ZNS name input","what":"A pasted name with a closing full stop, a zero-width space or an ideographic full stop is marked as an invalid address instead of being looked up.","before":"maria.zec. is an invalid address","after":"looked up as maria.zec; fork commit e2ec5a9","evidence":[{"label":"upstream code (L22)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/znsName.ts#L22"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"Z10","project":"zingo","severity":"ux","found_by":"name","status":"observed","where":"Zingo Mobile (upstream or our fork's badge logic)","what":"A cashier invoice (a shop order memo) is labelled \"Donation\".","before":"seen during the live payments of 19 Dec","after":"evidence pending: a screen recording, and which code labels it (it may be our own fork's badge logic)","evidence":[]},{"id":"Z11","project":"zingo","severity":"spec","found_by":"name","status":"documented","where":"Zingo Mobile, parseZcashURI","what":"An unknown parameter that does not start with req- refuses the whole request; ZIP 321 says it SHOULD be ignored.","before":"the request is refused","after":"kept as it is in our fork (upstream's own tests pin it); a question, not a bug report","evidence":[{"label":"upstream code (L160)","url":"zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/parseZcashURI.ts#L160"},{"label":"fork: UPSTREAM_BUGS","url":"waynescript1-ctrl/zingo-zns-profile/blob/zns-profile-verification/docs/UPSTREAM_BUGS.md"}]},{"id":"R1","project":"librustzcash","severity":"spec","found_by":"zip321","status":"drafted","where":"zip321 crate 0.11.0 (and zcash-devtool inspect, which uses it)","what":"3 MUST violations: zcash: is accepted as a request with 0 payments; label=%ZZ and label=ab%4 are accepted with the raw %.","before":"3 MUST violations (132/147 agree); zcash-devtool fails the same 15 vectors","after":"documented vector by vector; issue drafted, not filed","evidence":[{"label":"CONFORMANCE: zip321 crate","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#zip321-crate-0110-rust-132147"},{"label":"raw results","url":"waynescript1-ctrl/zip321-kit/blob/main/tools/conformance/results/zip321-crate-0-11-0-rust.json"},{"label":"DEVTOOL.md","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/DEVTOOL.md"}]},{"id":"R2","project":"librustzcash","severity":"spec","found_by":"zip321","status":"drafted","where":"zip321 crate 0.11.0","what":"URIs the grammar allows are refused (&flag, &&); from_uri takes no network, so every caller must check it; zcash:? returns an empty request.","before":"&flag and && refused; a mainnet address accepted on a testnet wallet","after":"documented; part of the same drafted issue","evidence":[{"label":"CONFORMANCE: zip321 crate","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#zip321-crate-0110-rust-132147"}]},{"id":"N1","project":"npm","severity":"spec","found_by":"zip321","status":"drafted","where":"npm @z-labs/zip321 0.1.1","what":"39 MUST violations: memos to transparent addresses, memos over 512 bytes, amounts over 21 M ZEC, unknown req-, missing addresses, % outside qchar, Sprout; no address checks at all.","before":"39 MUST violations (83/147 agree)","after":"documented vector by vector; issue drafted, not filed","evidence":[{"label":"CONFORMANCE: @z-labs/zip321","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#z-labszip321-011-npm-83147"},{"label":"raw results","url":"waynescript1-ctrl/zip321-kit/blob/main/tools/conformance/results/z-labs-zip321-0-1-1-npm.json"}]},{"id":"D1","project":"devtool","severity":"ux","found_by":"fund","status":"documented","where":"zcash-devtool inspect @8bb1378","what":"inspect does not print the Ironwood pool (no code for ironwood_bundle()): a V6/NU8 lookup shows only id, block, version and branch.","before":"no outputs or memos for any NU8 transaction","after":"documented with transcripts; we read pools and memos through a view-only wallet instead; not filed","evidence":[{"label":"devtool checks","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/devtool/README.md"}]},{"id":"D2","project":"devtool","severity":"ux","found_by":"fund","status":"documented","where":"zcash-devtool inspect","what":"inspect cannot take a viewing key to decrypt one transaction; only a view-only wallet (init-fvk, sync, enhance) shows outputs and memos, and without enhance it says \"0 memos\".","before":"one transaction cannot be checked from a published viewing key","after":"documented with transcripts; not filed","evidence":[{"label":"devtool checks","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/devtool/README.md"}]},{"id":"D3","project":"devtool","severity":"ux","found_by":"zip321","status":"documented","where":"zcash-devtool inspect","what":"A rejected ZIP 321 URI gives no reason (\"String does not match known Zcash data formats.\", exit 2), and future memos are shown only by their first byte.","before":"no reason for a refused link","after":"documented; zip321-kit gives the reason in plain words; not filed","evidence":[{"label":"zip321-kit DEVTOOL.md","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/DEVTOOL.md"}]},{"id":"O1","project":"overpay","severity":"ux","found_by":"fund","status":"documented","where":"Overpay API, merchant credits","what":"No credits call takes a memo, so a credit load cannot carry a reference; a load is tied to a request only by amount and time.","before":"a load cannot be matched to its request by reference","after":"documented (OpenAPI read 19 Dec); our reload request carries its own memo; not filed","evidence":[{"label":"OVERPAY.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/OVERPAY.md"}]},{"id":"O2","project":"overpay","severity":"ux","found_by":"fund","status":"documented","where":"Overpay API, merchant credits","what":"Loads below $1 are not credited and credits cannot be withdrawn, so a small service has to batch its reloads.","before":"small reloads are lost to the minimum","after":"our treasury tool does not write a reload below $1; not filed","evidence":[{"label":"OVERPAY.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/OVERPAY.md"}]},{"id":"G1","project":"zcg","severity":"process","found_by":"fund","status":"published","where":"Zcash Community Grants tracker and forum","what":"18 unpaid milestones in 10 open grants ($448,375) are past the tracker's estimated date with no report post found since the last payout. An estimate is a plan, not an agreed deadline.","before":"not visible in one place","after":"listed with a source link for every value; published as questions, not findings about any grantee","evidence":[{"label":"zcg_replay/REPORT.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/zcg_replay/REPORT.md"}]},{"id":"G2","project":"zcg","severity":"process","found_by":"fund","status":"published","where":"Zcash Community Grants forum","what":"31 of 164 checkable payout days, in 10 grants, had no report post in the grant's thread since the previous payout. Reports may exist elsewhere (GitHub, calls, another account).","before":"not visible in one place","after":"published as questions with links","evidence":[{"label":"zcg_replay/REPORT.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/zcg_replay/REPORT.md"}]},{"id":"G3","project":"zcg","severity":"process","found_by":"fund","status":"published","where":"Zcash Community Grants tracker","what":"31 milestones carry $0 (amount not yet set), and 12 grants do not fit a fixed milestone model as recorded.","before":"data gaps not listed","after":"published as a data-hygiene note","evidence":[{"label":"zcg_replay/REPORT.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/zcg_replay/REPORT.md"}]},{"id":"G4","project":"zcg","severity":"process","found_by":"fund","status":"drafted","where":"ZIP 1014 / 1015 / 1016 / 2001 / 271","what":"Nothing on chain ties a payout to its vote or to a delivered milestone; reports and conflict disclosures have no on-chain format.","before":"a payout cannot be checked against its vote from the chain","after":"Ashyq Qor's memo format and audit do it on testnet; drafted as a ZIP, not submitted","evidence":[{"label":"ZCASH_GOVERNANCE_CASE.md","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/ZCASH_GOVERNANCE_CASE.md"},{"label":"ZIP draft","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md"}]}],"conformance":[{"parser":"Unstoppable Wallet AddressUriParser (fork at 13327a9, before the fix)","agree":100,"must":17,"ours":"127/147, 0 MUST at 56ff1d4a5"},{"parser":"@z-labs/zip321 0.1.1 (npm)","agree":83,"must":39,"ours":""},{"parser":"zip321 crate 0.11.0 (Rust)","agree":132,"must":3,"ours":""},{"parser":"zcash-devtool inspect @8bb1378","agree":132,"must":3,"ours":""},{"parser":"zcash-zip321 0.1.1 (npm)","agree":145,"must":0,"ours":""},{"parser":"zip321-kit (Python and JS)","agree":147,"must":0,"ours":"ours"}],"own":[{"what":"The builder refused what the parser returned, and the Python and JS parsers disagreed on one error.","where":"zip321-kit (found by fuzzing, F9)","status":"fixed, property tests keep it","url":"waynescript1-ctrl/zip321-kit/blob/main/docs/FUZZING.md"},{"what":"The run-2 fund wallet holds two PROP|P1 anchors for baspana-almaty; seen with zcash-devtool.","where":"Ashyq Qor audit","status":"fixed: the first anchor binds, a re-pin is reported as FAIL (eed5c46, tests/test_anchor_first_pin.py)","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/LIVE_RUN.md#the-same-wallet-today-one-re-pin-flag"},{"what":"Run 1's spend was mined before the result was final, and its audit still passed.","where":"Ashyq Qor tally","status":"fixed: rule before_finality","url":"waynescript1-ctrl/ashyq-qor/blob/main/docs/LIVE_RUN_1.md"},{"what":"A memo to a draft tutest1 address is accepted by the fork's parser.","where":"Unstoppable KZ fork","status":"open, listed in the fork's README","url":"waynescript1-ctrl/unstoppable-kazakhstan/blob/kazakhstan-edition/README.md"}]}/* /findings-data */;
  const fdArr = (x) => (Array.isArray(x) ? x : []);
  const fdProj = (p) => (fdArr(FD.projects).includes(p) && /^[a-z0-9]+$/.test(p) ? t(`fd_p_${p}`) : esc(String(p ?? "?").slice(0, 40)));
  const fdSev = (s) => (FD_SEV.includes(s) ? `<span class="pt-badge fd-sev fd-s-${s}">${t(`fd_sev_${s}`)}</span>` : `<span class="pt-badge fd-sev">${esc(String(s ?? "?").slice(0, 20))}</span>`);
  const fdSt = (s) => (FD_STATUS.includes(s) ? `<span class="pt-badge fd-st fd-st-${s}">${t(`fd_st_${s}`)}</span>` : `<span class="pt-badge fd-st">${esc(String(s ?? "?").slice(0, 20))}</span>`);
  const fdLink = (e) => (typeof e?.url === "string" && FD_URL.test(e.url) && !e.url.includes("..")
    ? ecoExt(`${ECO_GH}${e.url}`, esc(e?.label ?? "")) : `<span>${esc(e?.label ?? "")}</span>`);
  const fdEv = (f) => (fdArr(f?.evidence).length ? fdArr(f.evidence).map(fdLink).join(" · ") : `<em class="fd-pending">${t("fd_ev_pending")}</em>`);
  const fdId = (f) => (/^[A-Z][0-9]{1,2}$/.test(f?.id ?? "") ? f.id : "");
  const fdBA = (f) => `<p class="fd-ba"><span class="fd-b"><span class="pt-k">${t("fd_before")}</span> ${esc(f?.before ?? "")}</span>
      <span class="fd-a"><span class="fd-arrow" aria-hidden="true">→</span> <span class="pt-k">${t("fd_after")}</span> ${esc(f?.after ?? "")}</span></p>`;
  function fdRow(f) {
    const id = fdId(f), sev = FD_SEV.includes(f?.severity) ? f.severity : "", proj = fdArr(FD.projects).includes(f?.project) ? f.project : "";
    return `<li class="fd-row" data-sev="${sev}" data-proj="${esc(proj)}"${id ? ` id="f-${id}" tabindex="-1"` : ""}>
      <h3 class="fd-h"><span class="fd-id">${id || esc(String(f?.id ?? "?").slice(0, 8))}</span> ${fdSev(f?.severity)} ${fdSt(f?.status)}
        <span class="fd-where">${esc(f?.where ?? "")}</span></h3>
      <p class="fd-what">${esc(f?.what ?? "")}</p>
      ${fdBA(f)}
      <p class="fd-ev"><span class="pt-k">${t("fd_ev")}</span> ${fdEv(f)}</p></li>`;
  }
  function renderFindings() {
    setTitle(t("fd_title"));
    const rows = fdArr(FD.findings), total = rows.length;
    const projects = [...new Set(rows.map((f) => f?.project))].filter((p) => fdArr(FD.projects).includes(p));
    const fixed = rows.filter((f) => FD_FIXED.includes(f?.status)).length;
    const pulls = new Set(rows.flatMap((f) => fdArr(f?.evidence).map((e) => e?.url)).filter((u) => typeof u === "string" && FD_URL.test(u) && u.includes("/pull/"))).size;
    const sevCount = FD_SEV.map((s) => [s, rows.filter((f) => f?.severity === s).length]).filter(([, n]) => n);
    const top = rows.filter((f) => Number.isInteger(f?.top)).sort((a, b) => a.top - b.top);
    const opt = (v, label) => `<option value="${esc(v)}">${label}</option>`;
    const conf = fdArr(FD.conformance).map((r) => `<tr><th scope="row">${esc(r?.parser ?? "")}</th>
        <td data-l="${t("fd_c_agree")}">${esc(String(r?.agree ?? "?"))}/${esc(String(FD.vectors ?? "?"))}</td>
        <td data-l="${t("fd_c_must")}"><strong>${esc(String(r?.must ?? "?"))}</strong>${r?.ours ? ` <span class="hint">(${esc(r.ours)})</span>` : ""}</td></tr>`).join("");
    const own = fdArr(FD.own).map((o) => `<li><p>${esc(o?.what ?? "")} <span class="hint">${esc(o?.where ?? "")}</span></p>
        <p class="fd-own-st">${esc(o?.status ?? "")} ${fdLink({ url: o?.url, label: t("fd_ev") })}</p></li>`).join("");
    main.innerHTML = `
      <nav class="crumbs"><a href="#/">${t("all")}</a> · <a href="#/ecosystem">${t("eco_title")}</a></nav>
      <h1 class="camp-title">${t("fd_title")}</h1>
      <p class="audit-lead fd-lead">${t("fd_lead", { n: `<strong>${total}</strong>`, p: `<strong>${projects.length}</strong>`, f: `<strong>${fixed}</strong>`, r: `<strong>${pulls}</strong>` })}</p>
      <ul class="fd-sevs" aria-label="${t("fd_f_sev")}">${sevCount.map(([s, n]) => `<li>${fdSev(s)} <span class="fd-n">${n}</span></li>`).join("")}</ul>
      <section class="cmp-sec" aria-labelledby="fd-top-h">
        <h2 id="fd-top-h">${t("fd_top_h")}</h2>
        <ol class="fd-top">${top.map((f) => {
          const id = fdId(f);
          return `<li class="fd-card"><h3 class="fd-h">${id ? `<a class="fd-id" href="#/findings" data-f="${id}">${id}</a>` : ""} ${fdSev(f?.severity)} ${fdSt(f?.status)}</h3>
            <p class="fd-where">${esc(f?.where ?? "")}</p>${fdBA(f)}<p class="fd-ev">${fdEv(f)}</p></li>`;
        }).join("")}</ol>
      </section>
      <section class="cmp-sec" aria-labelledby="fd-all-h">
        <h2 id="fd-all-h">${t("fd_all_h")}</h2>
        <p class="hint">${t("fd_rows_note")}</p>
        <div class="fd-filters">
          <label for="fd-sev">${t("fd_f_sev")}</label>
          <select id="fd-sev">${opt("", t("fd_all_opt"))}${sevCount.map(([s, n]) => opt(s, `${t(`fd_sev_${s}`)} (${n})`)).join("")}</select>
          <label for="fd-proj">${t("fd_f_proj")}</label>
          <select id="fd-proj">${opt("", t("fd_all_opt"))}${projects.map((p) => opt(p, `${fdProj(p)} (${rows.filter((f) => f?.project === p).length})`)).join("")}</select>
          <span class="fd-count" role="status" aria-live="polite">${t("fd_showing", { n: total, t: total })}</span>
        </div>
        <ol class="fd-list">${rows.map(fdRow).join("")}</ol>
      </section>
      <section class="cmp-sec eco-sec" aria-labelledby="fd-conf-h">
        <h2 id="fd-conf-h">${t("fd_conf_h")}</h2>
        <p class="hint">${t("fd_conf_note", { v: esc(String(FD.vectors ?? "?")) })}</p>
        <div class="cmp-wrap" role="region" aria-labelledby="fd-conf-h" tabindex="0">
          <table class="bk-table eco-table fd-conf"><caption class="sr-only">${t("fd_conf_h")}</caption>
            <thead><tr><th scope="col">${t("fd_c_parser")}</th><th scope="col">${t("fd_c_agree")}</th><th scope="col">${t("fd_c_must")}</th></tr></thead>
            <tbody>${conf}</tbody></table>
        </div>
      </section>
      <section class="panel pt-check" aria-labelledby="fd-own-h">
        <h2 id="fd-own-h">${t("fd_own_h")}</h2>
        <ul class="fd-own">${own}</ul>
      </section>
      <section class="cmp-sec" aria-labelledby="fd-check-h">
        <h2 id="fd-check-h">${t("fd_check_h")}</h2>
        <p class="hint">${t("fd_access")}</p>
        <p class="hint">${ecoExt(`${ECO_GH}waynescript1-ctrl/ashyq-qor/blob/main/docs/FINDINGS.md`, t("fd_more"))} · <a href="#/ecosystem">${t("eco_title")}</a> · <a href="#/path">${t("pt_title")}</a></p>
      </section>`;
    const sel = (id) => main.querySelector?.(`#${id}`);
    const s1 = sel("fd-sev"), s2 = sel("fd-proj"), out = main.querySelector?.(".fd-count");
    const apply = () => {
      let n = 0;
      main.querySelectorAll(".fd-row").forEach((li) => {
        const ok = (!s1?.value || li.dataset.sev === s1.value) && (!s2?.value || li.dataset.proj === s2.value);
        li.hidden = !ok; n += ok ? 1 : 0;
      });
      if (out) out.textContent = n ? t("fd_showing", { n, t: total }) : t("fd_none");
    };
    s1?.addEventListener("change", apply); s2?.addEventListener("change", apply);
    main.querySelectorAll(".fd-top a[data-f]").forEach((a) => a.addEventListener("click", (ev) => {
      ev.preventDefault();
      if (s1) s1.value = ""; if (s2) s2.value = ""; apply();
      const row = document.getElementById(`f-${a.dataset.f}`);
      glide(row); row?.focus?.({ preventScroll: true });
    }));
  }

  function route() {
    if (location.hash !== "#/ai") stopAiPoll();
    if (location.hash === "#/mine") { stopPoll(); return renderMine(); }
    if (location.hash === "#/findings") { stopPoll(); return renderFindings(); }
    if (location.hash === "#/ecosystem") { stopPoll(); return renderEcosystem(); }
    if (location.hash === "#/path") { stopPoll(); return renderPath(); }
    if (location.hash === "#/books") { stopPoll(); return renderBooks(); }
    if (location.hash === "#/zcg") { stopPoll(); return renderZcg(); }
    if (location.hash === "#/club/anon") { stopPoll(); return renderClubAnon(); }
    if (location.hash === "#/club") { stopPoll(); return renderClub(); }
    if (location.hash === "#/ai") { stopPoll(); return renderAi(); }
    if (location.hash === "#/audit") { stopPoll(); return renderAudit().then(autoReceipt); }
    if (location.hash === "#/start") { stopPoll(); return renderFund(); }
    if (location.hash === "#/no-crypto") { stopPoll(); return renderNoCrypto(); }
    if (location.hash === "#/ask") { stopPoll(); return renderAsk(); }
    if (location.hash === "#/verify") { stopPoll(); return renderVerify(); }
    const tl = location.hash.match(/^#\/c\/([\w-]+)\/timeline$/);
    if (tl) { stopPoll(); return renderTimeline(tl[1]); }
    if (location.hash === "#/compare") { stopPoll(); return renderCompareIndex(); }
    const cmp = location.hash.match(/^#\/c\/([\w-]+)\/compare$/);
    if (cmp) { stopPoll(); return renderCompare(cmp[1]); }
    const m = location.hash.match(/^#\/c\/([\w-]+)(?:\/(donate|vote)(?:\/(\d{1,9}))?)?$/);
    if (m) {
      if (state.camp?.campaign.slug !== m[1]) state.vote = null;
      return renderCampaign(m[1]).then(() => deepLink(m[2], m[3] && Number(m[3])));
    }
    stopPoll();
    if (location.hash && location.hash !== "#/" && location.hash !== "#") return renderNotFound();
    return renderList();
  }

  // the page rises in once per navigation; re-renders inside a page (lookup, live refresh) stay still
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  let enterTimer;
  function enter() {
    main.classList.remove("enter"); void main.offsetWidth; main.classList.add("enter");
    clearTimeout(enterTimer); enterTimer = setTimeout(() => main.classList.remove("enter"), 1000);
  }
  const glide = (el) => el?.scrollIntoView({ block: "center", behavior: calm.matches ? "auto" : "smooth" });

  let rz;
  addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { drawStrip(); drawListStrips(); }, 120); });
  addEventListener("hashchange", () => {
    if (location.hash && !location.hash.startsWith("#/")) return;  // in-page anchors (#prop-1, #tx-...)
    if (location.hash === "#/audit") state.audit = null;  // fresh report every time the page is opened
    if (location.hash === "#/mine") state.mine = null;  // and fresh public ledgers
    enter(); route(); main.focus({ preventScroll: true }); scrollTo(0, 0); });

  applyChrome();
  api("/api/meta").then((m) => { state.meta = m; applyChrome(); }).catch(() => {}).finally(() => { enter(); route(); });
  checkHealth();
  setInterval(() => { if (!document.hidden) checkHealth(); }, 60000);
  // the map on the home page follows new donations while the page is open
  setInterval(async () => {
    const box = document.getElementById("kzmap");
    if (document.hidden || !box || box.hidden) return;
    const old = JSON.stringify(state.regions[state.lang]?.regions);
    let d;
    try { d = await loadRegions(true); } catch { return; }
    const now = document.getElementById("kzmap");
    if (now && JSON.stringify(d.regions) !== old) { now.innerHTML = regionMap(d); growLights(now); }
  }, 30000);
  // keep the ledger fresh while the page is open
  setInterval(async () => {
    if (document.hidden || !state.camp || !location.hash.startsWith("#/c/")) return;
    const before = JSON.stringify([state.camp.in.length, state.camp.out.length, state.camp.in[0]?.confirmations]);
    try { await loadCampaign(state.camp.campaign.slug); } catch { return; }
    const after = JSON.stringify([state.camp.in.length, state.camp.out.length, state.camp.in[0]?.confirmations]);
    if (before !== after && !state.request && !state.vote) {
      if (location.hash.endsWith("/timeline")) renderTimeline(state.camp.campaign.slug); else renderCampaign(state.camp.campaign.slug);
    }
  }, 30000);
})();
