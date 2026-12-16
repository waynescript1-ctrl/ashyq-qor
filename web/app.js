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
    let s = dict()[key] ?? window.I18N.en[key] ?? key;
    if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
    return s;
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const title = (c) => c[`title_${state.lang}`] || c.title_en;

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
  function kzt(zat) {
    const r = state.meta.zec_kzt;
    if (!r) return "";
    const v = Math.round((zat / ZAT) * r / 100) * 100;
    return t("kzt", { v: num(v) });
  }
  function when(ts) {
    const d = new Date(ts * 1000);
    if (state.lang === "kk") {
      const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
      return `${d.getDate()} ${KK_MONTHS[d.getMonth()]}, ${hm}`;
    }
    return new Intl.DateTimeFormat(dict().locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(ts * 1000));
  }
  const mask = (code) => (code ? `${code.slice(0, 4)}····` : "");
  const shortTx = (id) => `${id.slice(0, 8)}…${id.slice(-6)}`;
  const conf = (n) => (n > 0 ? t("conf_n", { n: num(n) }) : t("pending"));

  // ------------------------------------------------------------ api
  async function api(path, opts) {
    const r = await fetch(path, opts);
    const body = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(body.detail || r.status); e.status = r.status; e.detail = body.detail; throw e; }
    return body;
  }

  // ------------------------------------------------------------ the woven strip
  // Donations are woven left to right as stripes on the top row, in arrival order.
  // What is not yet raised toward the goal stays as bare warp threads.
  // The bottom row is the fund's spending on the same scale.
  const IN_COLORS = ["#0E5E73", "#1A8299", "#0A4A5B", "#3A9DB0", "#126E85"];
  const OUT_COLORS = ["#A3302B", "#C14A3B", "#7C231F"];

  function strip({ ins, outs, goal, width, mini = false, highlight = null }) {
    const W = Math.max(200, Math.floor(width));
    const raised = ins.reduce((a, x) => a + x.amount_zat, 0);
    const spent = outs.reduce((a, x) => a + x.amount_zat, 0);
    const scale = Math.max(goal || 0, raised, spent, 1);
    const px = (z) => (z / scale) * W;
    const topH = mini ? 22 : 76, gap = mini ? 3 : 18, botH = mini ? 9 : 34, pad = mini ? 0 : 14;
    const yTop = pad, yBot = pad + topH + gap, H = yBot + botH + (mini ? 0 : 6);
    let s = `<svg class="strip${mini ? " mini" : ""}" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-hidden="${mini}">`;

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
  function setTitle(s) { document.title = s ? `${s} | ${t("brand")}` : t("brand"); }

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
            <span>${t("donations_n", { n: c.donations })}</span>
            ${c.spends ? `<span>${t("spends_n", { n: c.spends })}</span>` : ""}
          </p>
        </a></li>`;
    }).join("");
    main.innerHTML = `
      <section class="intro">
        <h1>${t("hero")}</h1>
        <p>${t("hero_sub")}</p>
      </section>
      <section class="camps" aria-labelledby="camps-h">
        <h2 id="camps-h">${t("list_title")}</h2>
        <ul class="camp-list">${rows}</ul>
      </section>`;
    drawListStrips();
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
      <nav class="crumbs"><a href="#/">${t("all")}</a></nav>
      <h1 class="camp-title">${esc(title(c))}</h1>
      <div class="figs">
        ${fig("f-in", d.raised_zat, t("raised"))}
        ${fig("f-out", d.spent_zat, t("spent"))}
        ${fig("f-bal", d.balance_zat, t("balance"))}
      </div>
      <figure class="loom">
        <div class="loom-strip" id="strip"></div>
        <div class="loom-scale"><span>0</span><span>${t("goal")}: ${zec(c.goal_zat)} ZEC</span></div>
        <figcaption>${t("band_caption")}${state.meta.zec_kzt ? ` ${t("kzt_rate", { r: num(state.meta.zec_kzt) })}` : ""}</figcaption>
      </figure>
      <div class="cols">
        <aside class="side">
          <section class="panel donate" id="donate" aria-labelledby="don-h"></section>
          <section class="panel find" aria-labelledby="find-h">
            <h2 id="find-h">${t("find_title")}</h2>
            <form id="find-form" class="find-row" autocomplete="off">
              <label for="code-in" class="hint">${t("find_hint")}</label>
              <div class="inline">
                <input id="code-in" name="code" maxlength="12" spellcheck="false" autocapitalize="characters" placeholder="A1B2C3D4" value="${esc(state.highlight || "")}">
                <button class="btn">${t("find_btn")}</button>
              </div>
              <p class="msg" id="find-msg" role="status"></p>
            </form>
          </section>
        </aside>
        <div class="ledgers">
          ${ledgerIn(d.in)}
          ${ledgerOut(d.out)}
        </div>
      </div>
      ${verifyBlock(d.viewing_key)}`;
    drawStrip();
    renderDonate();
    bindCampaign();
  }

  function ledgerIn(rows) {
    const body = rows.length ? rows.map((tx) => `
      <tr id="tx-${esc(tx.txid)}" class="${tx.donor_code && tx.donor_code === state.highlight ? "mine" : ""}">
        <td class="amt" data-l="${t("col_amount")}"><b>${zec(tx.amount_zat)}</b> ZEC${kzt(tx.amount_zat) ? `<span class="kzt">${kzt(tx.amount_zat)}</span>` : ""}</td>
        <td class="when" data-l="${t("col_when")}">${when(tx.seen_at)}</td>
        <td class="code" data-l="${t("col_code")}"><span title="${t("tx")} ${esc(tx.txid)}">${tx.donor_code === state.highlight ? esc(tx.donor_code) : mask(tx.donor_code)}</span></td>
        <td class="note" data-l="${t("col_note")}">${esc(tx.note)}</td>
        <td class="cf ${tx.confirmations > 0 ? "" : "pend"}" data-l="${t("col_conf")}">${conf(tx.confirmations)}</td>
      </tr>`).join("") : `<tr><td colspan="5" class="empty">${t("empty_in")}</td></tr>`;
    return `<section class="ledger l-in" aria-labelledby="in-h">
      <h2 id="in-h">${t("in_title")} <span class="count">${rows.length}</span></h2>
      <table><thead><tr><th>${t("col_amount")}</th><th>${t("col_when")}</th><th>${t("col_code")}</th><th>${t("col_note")}</th><th>${t("col_conf")}</th></tr></thead>
      <tbody>${body}</tbody></table></section>`;
  }

  function ledgerOut(rows) {
    const body = rows.length ? rows.map((tx) => `
      <tr id="tx-${esc(tx.txid)}">
        <td class="amt" data-l="${t("col_amount")}"><b>${zec(tx.amount_zat)}</b> ZEC${kzt(tx.amount_zat) ? `<span class="kzt">${kzt(tx.amount_zat)}</span>` : ""}</td>
        <td class="when" data-l="${t("col_when")}">${when(tx.seen_at)}</td>
        <td class="note receipt" data-l="${t("col_receipt")}">${esc(tx.note)}<span class="txid">${t("tx")} ${shortTx(tx.txid)}</span></td>
        <td class="cf ${tx.confirmations > 0 ? "" : "pend"}" data-l="${t("col_conf")}">${conf(tx.confirmations)}</td>
      </tr>`).join("") : `<tr><td colspan="4" class="empty">${t("empty_out")}</td></tr>`;
    return `<section class="ledger l-out" aria-labelledby="out-h">
      <h2 id="out-h">${t("out_title")} <span class="count">${rows.length}</span></h2>
      <table><thead><tr><th>${t("col_amount")}</th><th>${t("col_when")}</th><th>${t("col_receipt")}</th><th>${t("col_conf")}</th></tr></thead>
      <tbody>${body}</tbody></table></section>`;
  }

  function verifyBlock(vk) {
    return `<section class="verify" aria-labelledby="ver-h">
      <div class="verify-in">
        <h2 id="ver-h">${t("verify_title")}</h2>
        <p class="lead">${t("verify_lead")}</p>
        <div class="vk">
          <label for="vk">${t("vk_label")}</label>
          <textarea id="vk" readonly rows="3" spellcheck="false">${esc(vk)}</textarea>
          <button class="btn light" data-copy="#vk">${t("copy")}</button>
        </div>
        <ol class="steps">
          <li>${t("v1")}</li><li>${t("v2")}</li><li>${t("v3")}</li>
        </ol>
        <p class="vnote">${t("v_note")}</p>
      </div>
    </section>`;
  }

  // ------------------------------------------------------------ donate flow
  const PRESETS = [0.1, 0.25, 0.5, 1];
  let chosen = 0.25;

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
          <p class="msg" id="don-msg" role="alert"></p>
          <button class="btn big">${t("get_link")}</button>
        </form>`;
      return;
    }
    box.innerHTML = `
      <h2 id="don-h">${t("donate_title")}</h2>
      <ol class="pay">
        <li>
          <h3>${t("step_pay")}</h3>
          <p class="hint">${t("scan")}</p>
          <div class="qr"><img src="/api/qr.svg?data=${encodeURIComponent(r.uri)}" alt="QR: ${esc(r.uri)}" width="220" height="220"></div>
          <div class="uri-row">
            <a class="btn" href="${esc(r.uri)}">${t("open_wallet")}</a>
            <button class="btn ghost" data-copy-text="${esc(r.uri)}">${t("copy")}</button>
          </div>
          <dl class="plain">
            <dt>${t("address")}</dt><dd><code>${esc(r.address)}</code> <button class="mini-copy" data-copy-text="${esc(r.address)}">${t("copy")}</button></dd>
            <dt>${t("amount")}</dt><dd><code>${zec(r.amount_zat, 8)} ZEC</code></dd>
            <dt>${t("memo")}</dt><dd><code>${esc(r.memo)}</code> <button class="mini-copy" data-copy-text="${esc(r.memo)}">${t("copy")}</button></dd>
          </dl>
        </li>
        <li>
          <h3>${t("step_code")}</h3>
          <p class="code-big"><span>${esc(r.donor_code)}</span><button class="mini-copy" data-copy-text="${esc(r.donor_code)}">${t("copy")}</button></p>
          <p class="hint">${t("code_hint")}</p>
        </li>
      </ol>
      <p class="status ${r.done ? "ok" : "wait"}" role="status">${r.done ? t("received") : t("waiting")}</p>
      <button class="btn ghost" id="don-again">${t("new_request")}</button>`;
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
    try {
      state.request = await api(`/api/campaigns/${encodeURIComponent(state.camp.campaign.slug)}/request`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ amount_zat: zat, note: f.querySelector("#don-note").value }),
      });
    } catch { msg.textContent = t("load_error"); return; }
    renderDonate();
    document.getElementById("donate").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    startPoll();
  }

  function startPoll() {
    stopPoll();
    state.pollTimer = setInterval(async () => {
      const r = state.request;
      if (!r || r.done) return stopPoll();
      try {
        await api(`/api/lookup/${r.donor_code}`);
        r.done = true; stopPoll();
        state.highlight = r.donor_code;
        await loadCampaign(r.campaign_slug);
        await renderCampaign(r.campaign_slug);
      } catch { /* still waiting */ }
    }, 4000);
  }
  function stopPoll() { if (state.pollTimer) clearInterval(state.pollTimer); state.pollTimer = null; }

  // ------------------------------------------------------------ find my donation
  async function submitFind(ev) {
    ev.preventDefault();
    const raw = document.getElementById("code-in").value;
    const code = raw.trim().toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
    const msg = document.getElementById("find-msg");
    msg.className = "msg";
    if (!/^[0-9A-HJKMNP-TV-Z]{8}$/.test(code)) { msg.textContent = t("bad_code"); return; }
    try {
      const tx = await api(`/api/lookup/${code}`);
      if (tx.campaign_slug && tx.campaign_slug !== state.camp.campaign.slug) {
        state.highlight = code; location.hash = `#/c/${tx.campaign_slug}`; return;
      }
      state.highlight = code;
      await loadCampaign(state.camp.campaign.slug);
      await renderCampaign(state.camp.campaign.slug);
      const m = document.getElementById("find-msg");
      m.className = "msg ok";
      m.textContent = `${t("found")} ${zec(tx.amount_zat)} ZEC, ${when(tx.seen_at)}, ${conf(tx.confirmations)}.`;
      document.getElementById("strip").scrollIntoView({ block: "center" });
    } catch (e) {
      msg.textContent = e.detail === "pending" ? t("pending_found") : t("not_found");
    }
  }

  // ------------------------------------------------------------ wiring
  function drawStrip() {
    const el = document.getElementById("strip");
    if (!el || !state.camp) return;
    const d = state.camp;
    el.innerHTML = strip({ ins: [...d.in].reverse(), outs: [...d.out].reverse(), goal: d.campaign.goal_zat, width: el.clientWidth, highlight: state.highlight });
  }

  function bindCampaign() {
    main.querySelector("#find-form")?.addEventListener("submit", submitFind);
  }

  main.addEventListener("submit", (ev) => { if (ev.target.id === "don-form") submitDonate(ev); });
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
    if (ev.target.id === "don-again") { stopPoll(); state.request = null; renderDonate(); return; }
    const cp = ev.target.closest("[data-copy], [data-copy-text]");
    if (cp) {
      const text = cp.dataset.copyText ?? document.querySelector(cp.dataset.copy).value;
      try { await navigator.clipboard.writeText(text); } catch {
        const ta = document.createElement("textarea"); ta.value = text; document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove();
      }
      const old = cp.textContent; cp.textContent = t("copied"); cp.classList.add("done");
      setTimeout(() => { cp.textContent = old; cp.classList.remove("done"); }, 1600);
    }
  });

  function renderMissing() { main.innerHTML = `<div class="void"><h1>${t("no_campaign")}</h1><p><a href="#/">${t("all")}</a></p></div>`; }
  function renderError() { main.innerHTML = `<div class="void"><h1>${t("load_error")}</h1></div>`; }

  function applyChrome() {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
    document.querySelectorAll("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
  }

  document.querySelector(".langs").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-lang]");
    if (!b || b.dataset.lang === state.lang) return;
    state.lang = b.dataset.lang;
    localStorage.setItem("aq-lang", state.lang);
    applyChrome();
    route();
  });

  function route() {
    const m = location.hash.match(/^#\/c\/([\w-]+)/);
    if (m) return renderCampaign(m[1]);
    stopPoll();
    return renderList();
  }

  let rz;
  addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { drawStrip(); drawListStrips(); }, 120); });
  addEventListener("hashchange", () => { route(); main.focus({ preventScroll: true }); scrollTo(0, 0); });

  applyChrome();
  api("/api/meta").then((m) => { state.meta = m; }).catch(() => {}).finally(route);
  // keep the ledger fresh while the page is open
  setInterval(async () => {
    if (document.hidden || !state.camp || !location.hash.startsWith("#/c/")) return;
    const before = JSON.stringify([state.camp.in.length, state.camp.out.length, state.camp.in[0]?.confirmations]);
    try { await loadCampaign(state.camp.campaign.slug); } catch { return; }
    const after = JSON.stringify([state.camp.in.length, state.camp.out.length, state.camp.in[0]?.confirmations]);
    if (before !== after && !state.request) renderCampaign(state.camp.campaign.slug);
  }, 30000);
})();
