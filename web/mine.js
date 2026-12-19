/* "My donation" (#/mine): everything a donor can learn about their own code from the public ledger the page
   already loaded. Pure functions, no network, no storage: the code is a function argument and nothing else.
   Used by web/app.js renderMine; tested in tests/test_mine_page.py. */
(function () {
  "use strict";

  const CODE = /^[0-9A-HJKMNP-TV-Z]{8}$/;
  const TXID = /^[0-9a-f]{64}$/;
  const arr = (x) => (Array.isArray(x) ? x : []);
  const int = (x) => (Number.isSafeInteger(x) && x >= 0 ? x : 0);
  const height = (tx) => (Number.isSafeInteger(tx?.block_height) && tx.block_height > 0 && tx.confirmations > 0 ? tx.block_height : null);
  // a memo field equal to the code: DISPUTE, review commit / reveal, sealed-ballot reveal and other memos that
  // name a code which the ledger does not file under it
  const namesCode = (tx, code) => typeof tx?.memo_raw === "string" && tx.memo_raw.split("|").includes(code);
  const memoTag = (tx) => { const f = String(tx?.memo_raw ?? "").split("|")[2] ?? ""; return /^[A-Z][A-Z0-9]{2,11}$/.test(f) ? f : ""; };
  const spendRef = (memo) => { const m = /^AQ1\|[^|]+\|OUT\|P(\d{1,9})\|/.exec(memo || ""); return m ? +m[1] : null; };

  /* Proportional attribution, one campaign. Coins inside a shielded wallet carry no label, so no spend can be
     tied to one gift. This splits every outgoing payment over the coins still in the fund at that block, in
     proportion to what each donor still had there: incoming rows (votes included: a vote is a real payment)
     add to the pool at their block, outgoing rows take from it, incoming first within a block. Unmined spends
     come last. What it returns is an estimate, and the page says so. */
  function attribute(camp, code) {
    const ev = [];
    for (const tx of arr(camp?.in)) {
      const h = height(tx);
      if (h != null) ev.push({ h, o: 0, tx, mine: tx.donor_code === code });
    }
    let last = 0;
    for (const tx of arr(camp?.out)) {
      const h = height(tx);
      ev.push({ h: h ?? Infinity, o: 1, tx, pending: h == null });
      if (h != null) last = Math.max(last, h);
    }
    ev.sort((a, b) => a.h - b.h || a.o - b.o);
    let pool = 0, mine = 0, put = 0, first = null;
    const spends = [];
    let fees = 0;
    for (const e of ev) {
      const amt = int(e.tx.amount_zat);
      if (e.o === 0) {
        pool += amt;
        if (e.mine) { mine += amt; put += amt; if (first == null) first = e.h; }
        continue;
      }
      const take = pool > 0 ? Math.min(1, amt / pool) : 0;
      const share = mine * take;
      pool = Math.max(0, pool - amt); mine = Math.max(0, mine - share);
      if (first == null) continue;  // before the donor's first coin: none of it was theirs
      if (e.tx.kind === "spend") {
        spends.push({ txid: e.tx.txid, amount_zat: amt, block: e.pending ? null : e.h, pending: !!e.pending,
                      note: e.tx.note, proposal: spendRef(e.tx.memo_raw), share_zat: Math.round(share),
                      pct: amt > 0 ? (100 * share) / amt : 0 });
      } else fees += share;
    }
    const spent = spends.reduce((a, s) => a + s.share_zat, 0);
    return { put_zat: put, spends, spent_zat: spent, fees_zat: Math.round(fees), left_zat: Math.max(0, Math.round(mine)) };
  }

  function voteRows(camp, code) {
    const out = [];
    for (const r of arr(camp?.proposals)) for (const v of arr(r?.votes)) {
      if (v?.donor_code !== code) continue;
      out.push({ proposal: r.proposal || {}, choice: v.choice, level: v.level, status: v.status, weight_zat: v.weight_zat,
                 capped_from_zat: v.capped_from_zat, txid: v.txid, block: Number.isSafeInteger(v.block_height) ? v.block_height : null });
    }
    return out;
  }

  /* compute(code, txid, campaigns): code is a normalized donor code or "", txid "" or 64 hex. With a txid alone the
     code is the one of that incoming row. Returns {code, error, camps: [...], totals}; never throws on odd data. */
  function compute(code, txid, camps) {
    camps = arr(camps).filter((c) => c && c.campaign && typeof c.campaign.slug === "string");
    txid = String(txid || "").trim().toLowerCase();
    if (txid && !TXID.test(txid)) return { error: "bad_txid" };
    let row = null;
    if (txid) {
      for (const c of camps) for (const tx of arr(c.in)) if (tx?.txid === txid) row = { c, tx };
      if (!row) return { error: "txid_unknown" };
      if (!code) code = row.tx.donor_code || "";
      if (!code || !CODE.test(code)) return { error: "txid_no_code" };
      if (row.tx.donor_code !== code && !namesCode(row.tx, code)) return { error: "txid_not_yours" };
    }
    if (!CODE.test(code || "")) return { error: "bad_code" };
    const out = [];
    for (const c of camps) {
      const ins = arr(c.in);
      const gifts = ins.filter((tx) => tx?.kind === "donation" && tx.donor_code === code)
        .map((tx) => ({ txid: tx.txid, amount_zat: int(tx.amount_zat), block: height(tx), note: tx.note, seen_at: tx.seen_at }));
      const votes = voteRows(c, code);
      const other = ins.filter((tx) => tx && tx.kind !== "donation" && tx.kind !== "vote" && (tx.donor_code === code || namesCode(tx, code)))
        .map((tx) => ({ txid: tx.txid, kind: tx.kind, tag: memoTag(tx), amount_zat: int(tx.amount_zat), block: height(tx), note: tx.note }));
      if (!gifts.length && !votes.length && !other.length) continue;
      out.push({ campaign: c.campaign, gifts, votes, other, money: attribute(c, code) });
    }
    const sum = (f) => out.reduce((a, c) => a + f(c), 0);
    return {
      code, txid, error: out.length ? "" : "not_found", camps: out,
      totals: {
        gifts: sum((c) => c.gifts.length), given_zat: sum((c) => c.gifts.filter((g) => g.block != null).reduce((a, g) => a + g.amount_zat, 0)),
        pending_zat: sum((c) => c.gifts.filter((g) => g.block == null).reduce((a, g) => a + g.amount_zat, 0)),
        votes: sum((c) => c.votes.length), counted: sum((c) => c.votes.filter((v) => v.status === "counted").length),
        spent_zat: sum((c) => c.money.spent_zat), left_zat: sum((c) => c.money.left_zat),
      },
    };
  }

  window.AQMine = { compute, attribute };
})();
