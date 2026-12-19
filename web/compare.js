/* Compare page (#/c/<slug>/compare): a campaign's proposals side by side and its spending over time.
   Pure functions over the /api/campaigns/<slug> answer; app.js passes its text and number helpers in.
   Works the same on the live API, the demo chain and the frozen snapshots (no extra API call). */
(function (root) {
  "use strict";

  var ANCHOR = /^AQ1\|[^|]+\|PROP\|P(\d+)\|/;
  var SPEND = /^AQ1\|[^|]+\|OUT\|P(\d+)\|(?:[Mm]([1-9][0-9]?)\s*\|)?/;
  var confirmed = function (tx) { return tx.block_height != null && tx.confirmations > 0; };

  // proposals in id order, with what the comparison needs and nothing computed twice
  function proposals(camp) {
    return (camp.proposals || []).slice().sort(function (a, b) { return a.proposal.id - b.proposal.id; }).map(function (r) {
      var flagged = (r.spends || []).filter(function (s) { return s.flag; });
      return {
        r: r, id: Number(r.proposal.id),
        voted_zat: r.yes_zat + r.no_zat,
        flagged_zat: flagged.reduce(function (a, s) { return a + s.amount_zat; }, 0),
        flagged: flagged,
      };
    });
  }

  // confirmed rows in chain order with running totals: what came in and what went out, block by block
  function timeline(camp) {
    var rows = [];
    (camp.in || []).forEach(function (tx) { if (confirmed(tx)) rows.push({ dir: "in", tx: tx }); });
    (camp.out || []).forEach(function (tx) { if (confirmed(tx)) rows.push({ dir: "out", tx: tx }); });
    rows.sort(function (a, b) {
      return a.tx.block_height - b.tx.block_height || (a.dir === b.dir ? 0 : a.dir === "in" ? -1 : 1) || (a.tx.txid < b.tx.txid ? -1 : 1);
    });
    var raised = 0, spent = 0;
    return rows.map(function (x) {
      if (x.dir === "in") raised += x.tx.amount_zat; else spent += x.tx.amount_zat;
      var m = x.dir === "out" ? (ANCHOR.exec(x.tx.memo_raw || "") || null) : null;
      var s = x.dir === "out" && !m ? SPEND.exec(x.tx.memo_raw || "") : null;
      return {
        dir: x.dir, tx: x.tx, h: x.tx.block_height, raised: raised, spent: spent,
        anchor: m ? Number(m[1]) : null, pid: s ? Number(s[1]) : null, milestone: s && s[2] ? Number(s[2]) : null,
      };
    });
  }

  function chart(points, h) {
    // a step chart of raised and spent against block height; the table under it carries the same numbers
    if (!points.length) return "";
    var W = 640, H = 180, L = 4, R = 4, T = 10, B = 22;
    var h0 = points[0].h, h1 = points[points.length - 1].h, last = points[points.length - 1];
    var top = Math.max(last.raised, last.spent, 1);
    var x = function (hh) { return L + (h1 > h0 ? (hh - h0) / (h1 - h0) : 1) * (W - L - R); };
    var y = function (z) { return T + (1 - z / top) * (H - T - B); };
    function path(key) {
      var d = "M" + x(h0).toFixed(1) + " " + y(0).toFixed(1), prev = 0;
      points.forEach(function (p) {
        d += " L" + x(p.h).toFixed(1) + " " + y(prev).toFixed(1) + " L" + x(p.h).toFixed(1) + " " + y(p[key]).toFixed(1);
        prev = p[key];
      });
      return d + " L" + (W - R) + " " + y(prev).toFixed(1);
    }
    var label = h.t("cmp_chart", { a: h.num(h0), b: h.num(h1), r: h.zec(last.raised), s: h.zec(last.spent) });
    return '<figure class="cmp-chart"><svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + h.esc(label) + '" preserveAspectRatio="none">' +
      '<line class="cmp-axis" x1="' + L + '" y1="' + y(0).toFixed(1) + '" x2="' + (W - R) + '" y2="' + y(0).toFixed(1) + '"/>' +
      '<path class="cmp-raised" d="' + path("raised") + '"/><path class="cmp-spent" d="' + path("spent") + '"/></svg>' +
      '<figcaption><span class="cmp-key cmp-key-in">' + h.t("raised") + " " + h.zec(last.raised) + " ZEC</span> " +
      '<span class="cmp-key cmp-key-out">' + h.t("spent") + " " + h.zec(last.spent) + " ZEC</span> " +
      '<span class="hint">' + h.t("tl_block", { h: h.num(h0) }) + " → " + h.t("tl_block", { h: h.num(h1) }) + "</span></figcaption></figure>";
  }

  function what(p, h) {
    if (p.dir === "in") return h.esc(p.tx.kind === "vote" ? h.t("cmp_vote_in") : h.t("cmp_donation_in"));
    if (p.anchor != null) return h.esc(h.t("cmp_anchor_fee", { id: p.anchor }));
    if (p.pid != null) return '<span class="pid">P' + p.pid + "</span>" + (p.milestone ? ' <span class="pid">M' + p.milestone + "</span>" : "") + " " + h.esc(p.tx.note || "");
    return h.esc(h.t("cmp_other_out")) + (p.tx.note ? ": " + h.esc(p.tx.note) : "");
  }

  function render(camp, h, campaigns) {
    var c = camp.campaign, ps = proposals(camp), lang = h.lang;
    var others = (campaigns || []).filter(function (x) { return x.campaign.slug !== c.slug && x.proposals; }).map(function (x) {
      return '<a href="#/c/' + h.esc(x.campaign.slug) + '/compare">' + h.esc(h.title(x.campaign)) + "</a>";
    }).join(" · ");
    var head = '<nav class="crumbs"><a href="#/">' + h.t("all") + '</a> · <a href="#/c/' + h.esc(c.slug) + '">' + h.esc(h.title(c)) + "</a></nav>" +
      '<h1 class="camp-title">' + h.t("cmp_title") + "</h1>" +
      '<p class="audit-lead">' + h.esc(h.title(c)) + ". " + h.t("cmp_lead") + "</p>" +
      (others ? '<p class="hint">' + h.t("cmp_others") + " " + others + "</p>" : "");

    var table;
    if (!ps.length) {
      table = '<p class="empty-note">' + h.t("cmp_empty") + "</p>";
    } else {
      var row = function (label, cell) {
        return '<tr><th scope="row">' + label + "</th>" + ps.map(function (p) { return "<td>" + cell(p) + "</td>"; }).join("") + "</tr>";
      };
      var money = function (z) { return "<b>" + h.zec(z) + "</b> ZEC"; };
      table = '<div class="cmp-wrap" role="region" aria-labelledby="cmp-h" tabindex="0"><table class="cmp">' +
        '<caption class="sr-only">' + h.t("cmp_props_h") + "</caption>" +
        '<thead><tr><th scope="col"><span class="sr-only">' + h.t("cmp_what") + "</span></th>" + ps.map(function (p) {
          return '<th scope="col"><a href="#/c/' + h.esc(c.slug) + "/vote/" + p.id + '"><span class="pid">P' + p.id + "</span></a> " +
            h.esc(p.r.proposal["title_" + lang] || p.r.proposal.title_en) + "</th>";
        }).join("") + "</tr></thead><tbody>" +
        row(h.t("cmp_status"), function (p) { return '<span class="pst cmp-st-' + h.esc(p.r.status) + '">' + h.t("ps_" + p.r.status) + "</span>" + (p.r.finalized ? " <span class=\"hint\">" + h.t("cmp_final") + "</span>" : ""); }) +
        row(h.t("p_amount"), function (p) { return money(p.r.proposal.amount_zat) + (h.kzt(p.r.proposal.amount_zat) ? ' <span class="kzt">' + h.kzt(p.r.proposal.amount_zat) + "</span>" : ""); }) +
        row(h.t("cmp_yes"), function (p) { return money(p.r.yes_zat) + " · " + h.tn("voters_n", p.r.yes_voters); }) +
        row(h.t("cmp_no"), function (p) { return money(p.r.no_zat) + " · " + h.tn("voters_n", p.r.no_voters); }) +
        row(h.t("cmp_turnout"), function (p) { return h.t("cmp_turnout_v", { v: h.zec(p.voted_zat), e: h.zec(p.r.eligible_zat) }) + (p.r.quorum_zat ? ' <span class="hint">' + h.t("p_quorum", { v: h.zec(p.r.quorum_zat) }) + "</span>" : ""); }) +
        row(h.t("p_deadline"), function (p) { return h.t("tl_block", { h: h.num(p.r.proposal.deadline_height) }); }) +
        row(h.t("p_disclosure"), function (p) {
          var d = p.r.proposal["disclosure_" + lang] || p.r.proposal.disclosure_en || p.r.proposal.disclosure_ru || p.r.proposal.disclosure_kk || "";
          return d ? h.esc(d) : '<span class="hint">' + h.t("p_disclosure_none") + "</span>";
        }) +
        row(h.t("p_milestones"), function (p) {
          if (!(p.r.milestones || []).length) return '<span class="hint">' + h.t("cmp_no_ms") + "</span>";
          return '<ul class="cmp-ms">' + p.r.milestones.map(function (m) {
            var over = m.spent_zat > m.amount_zat;
            return '<li><span class="pid">M' + Number(m.n) + "</span> " + h.esc(m["title_" + lang] || m.title_en) + ' <span class="' + (over ? "flag" : "hint") + '">' +
              h.t("ms_spent", { s: h.zec(m.spent_zat), a: h.zec(m.amount_zat) }) + "</span></li>";
          }).join("") + "</ul>";
        }) +
        row(h.t("cmp_paid"), function (p) { return h.t("ms_spent", { s: h.zec(p.r.spent_zat), a: h.zec(p.r.proposal.amount_zat) }); }) +
        row(h.t("cmp_flagged"), function (p) {
          return p.flagged.length ? '<span class="flag">' + h.zec(p.flagged_zat) + " ZEC</span> " + p.flagged.map(function (s) { return h.t("flag_" + s.flag); }).join("; ")
            : '<span class="hint">' + h.t("cmp_none") + "</span>";
        }) +
        row(h.t("cmp_flags"), function (p) {
          var f = (p.r.flags || []).filter(function (x) { return !p.flagged.some(function (s) { return s.flag === x; }); });
          return f.length ? f.map(function (x) { return '<span class="flag">' + h.t("flag_" + x) + "</span>"; }).join(" ") : '<span class="hint">' + h.t("cmp_none") + "</span>";
        }) +
        "</tbody></table></div>";
    }

    var pts = timeline(camp);
    var outs = pts.filter(function (p) { return p.dir === "out"; });
    var spendTable = outs.length ? '<div class="cmp-wrap" role="region" aria-labelledby="cmp-t-h" tabindex="0"><table class="cmp cmp-time">' +
      '<caption class="sr-only">' + h.t("cmp_time_h") + "</caption>" +
      '<thead><tr><th scope="col">' + h.t("block") + '</th><th scope="col">' + h.t("cmp_what") + '</th><th scope="col">' + h.t("col_amount") +
      '</th><th scope="col">' + h.t("cmp_spent_sofar") + '</th><th scope="col">' + h.t("cmp_raised_sofar") + "</th></tr></thead><tbody>" +
      outs.map(function (p) {
        return '<tr><td class="num">' + h.num(p.h) + "</td><td>" + what(p, h) + '</td><td class="num">' + h.zec(p.tx.amount_zat) +
          ' ZEC</td><td class="num">' + h.zec(p.spent) + ' ZEC</td><td class="num">' + h.zec(p.raised) + " ZEC</td></tr>";
      }).join("") + "</tbody></table></div>" : '<p class="empty-note">' + h.t("empty_out") + "</p>";

    return head +
      '<section class="cmp-sec" aria-labelledby="cmp-h"><h2 id="cmp-h">' + h.t("cmp_props_h") + "</h2>" + table + "</section>" +
      '<section class="cmp-sec" aria-labelledby="cmp-t-h"><h2 id="cmp-t-h">' + h.t("cmp_time_h") + "</h2>" +
      '<p class="hint">' + h.t("cmp_time_lead") + "</p>" + chart(pts, h) + spendTable + "</section>";
  }

  var api = { proposals: proposals, timeline: timeline, render: render };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.AqCompare = api;
})(typeof window !== "undefined" ? window : globalThis);
