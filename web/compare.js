/* Compare page (#/c/<slug>/compare): a campaign's proposals side by side and its spending over time.
   Pure functions over the /api/campaigns/<slug> answer; app.js passes its text and number helpers in.
   Works the same on the live API, the demo chain and the frozen snapshots (no extra API call). */
(function (root) {
  "use strict";

  var ARG_KINDS = ["for", "against", "if_approved", "if_rejected"];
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
        // arguments and consequences: optional proposal field (core.governance.check_arguments), rows only when one has them
        (ps.some(function (p) { return p.r.proposal.arguments && Object.keys(p.r.proposal.arguments).length; }) ?
          ARG_KINDS.map(function (k) {
            return row(h.t("cmp_arg_" + k), function (p) {
              var a = (p.r.proposal.arguments || {})[k] || {};
              var s = a[lang] || a.en || a.ru || a.kk || "";
              return s ? h.esc(s) : '<span class="hint">' + h.t("cmp_arg_none") + "</span>";
            });
          }).join("") : "") +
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
      '<p class="hint">' + h.t("cmp_time_lead") + "</p>" + chart(pts, h) + spendTable + "</section>" +
      projectsSection(h) + fitsSection(h);
  }

  // ---- other projects of the same track, read from their public READMEs and code (docs/PRIOR_ART.md has the
  // sources and the commit each row was read at). Static text, escaped like everything else.
  var GH = "https://github.com/";
  var NOPE = { kk: "Жоқ", ru: "Нет", en: "No" };
  var NOVOTE = { kk: "Дауыс беру жоқ", ru: "Голосования нет", en: "No voting" };
  var NOPAY = { kk: "Төлем жоқ", ru: "Платежей нет", en: "No payments" };
  var PROJECTS = [
    { name: "Ashyq Qor", repo: "waynescript1-ctrl/ashyq-qor", ours: true, c: {
      confirm: { kk: "Жарияланған қарау кілті бар кез келген адам: python -m core.audit verify", ru: "Любой с опубликованным ключом просмотра: python -m core.audit verify", en: "Anyone with the published viewing key: python -m core.audit verify" },
      flow: { kk: "Төлем мемосы ұсыныс пен кезеңді атайды; нәтиже түпкілікті болғанға дейінгі төлем белгіленеді (core/governance.py)", ru: "Мемо выплаты называет предложение и этап; выплата до окончательного итога помечается (core/governance.py)", en: "The spend memo names the proposal and milestone; a payout before the result is final is flagged (core/governance.py)" },
      payouts: { kk: "Кезеңдік төлемдер; дау тудырған төлем мөрленген шешімге дейін ұсталады; Mör мөрлері (tests/test_disputes.py)", ru: "Выплаты по этапам; спорная выплата удержана до запечатанного решения; печати Mör (tests/test_disputes.py)", en: "Milestone payouts; a disputed payout is held until a sealed resolution; Mör seals (tests/test_disputes.py)" },
      ballot: { kk: "Донордың бүркеншік коды; дауыстар кілтпен көрінеді, жасырын емес", ru: "Псевдонимный код донора; голоса видны с ключом, не тайные", en: "Pseudonymous donor code; votes are readable with the key, not secret" },
      txid: { kk: "Testnet: 37dad241… (бір қайырмалдық жолы), 2- және 3-жүгіріс; mainnet: 5161a2d6…, 1bbac18f…", ru: "Testnet: 37dad241… (путь одного пожертвования), прогоны 2 и 3; mainnet: 5161a2d6…, 1bbac18f…", en: "Testnet: 37dad241… (path of one donation), runs 2 and 3; mainnet: 5161a2d6…, 1bbac18f…" },
      mainnet: { kk: "Тек ақылы есеп қызметі: екі сату, 19.12.2026 және 20.12.2026; қордың өзі testnet-те", ru: "Только сервис платных отчётов: две продажи, 19.12.2026 и 20.12.2026; сам фонд на testnet", en: "Paid-report service only: two sales, 19 and 20 Dec 2026; the fund itself is on testnet" },
      tests: { kk: "2000-нан астам, офлайн (pytest -q)", ru: "Более 2000, офлайн (pytest -q)", en: "Over 2,000, offline (pytest -q)" },
      ai: { kk: "Иә: есептер ZEC-пен төленеді; Overpay кредиттері қолмен толтырылады (tools treasury)", ru: "Да: отчёты оплачиваются в ZEC; кредиты Overpay пополняются вручную (tools treasury)", en: "Yes: reports are paid in ZEC; Overpay credits are reloaded by hand (tools treasury)" },
      stronger: { kk: "Біз әлсізбіз: дауыстар жасырын емес, mainnet-те қор жоқ", ru: "Где мы слабее: голоса не тайные, фонда на mainnet нет", en: "Where we are weaker: votes are not secret, no fund on mainnet" } } },
    { name: "VoteZ", repo: "EpocliptiX1/Zcash-Vote", c: {
      confirm: { kk: "Қайырмалдық емес. Салмақты тіркеуші қарау кілттерімен оқиды (A жолы) немесе тіркеушісіз ZK-дәлел (B жолы)", ru: "Не пожертвования. Веса читает регистратор по ключам просмотра (путь A) или ZK-доказательство без регистратора (путь B)", en: "Not donations. Weights are read by a registrar with viewing keys (path A) or proven in ZK with no registrar (path B)" },
      flow: { kk: "Тек санау; төлем дауысқа байланбаған", ru: "Только подсчёт; выплаты к голосу не привязаны", en: "Tally only; no payout is tied to the vote" },
      payouts: NOPE,
      ballot: { kk: "Жасырын ZK-бюллетеньдер: браузерде Groth16; 3/5 шекті кілтпен Halo2", ru: "Тайные ZK-бюллетени: Groth16 в браузере; Halo2 с пороговым ключом 3 из 5", en: "Zero-knowledge ballots: Groth16 in the browser; Halo2 with a 3-of-5 threshold key" },
      txid: { kk: "Testnet жүгірістері examples/-те; README-де txid жоқ", ru: "Прогоны testnet в examples/; txid в README нет", en: "Testnet runs in examples/; no txid in the README" },
      mainnet: { kk: "Жоқ: тек testnet", ru: "Нет: только testnet", en: "No: testnet only" },
      tests: { kk: "24 (npm test)", ru: "24 (npm test)", en: "24 (npm test)" },
      ai: NOPE,
      stronger: { kk: "ZK-дәлелмен жасырын дауыс; бізде дауыстар бүркеншік қана", ru: "Тайное голосование с ZK-доказательствами; у нас голоса только псевдонимные", en: "Secret ballots with zero-knowledge proofs; ours are only pseudonymous" } } },
    { name: "VEILCARE", repo: "zhanpi1991-hub/VELICARE", c: {
      confirm: { kk: "Оператор растайды: txid-ті токенмен жібереді", ru: "Подтверждает оператор: присылает txid с токеном", en: "Operator-attested: the operator posts the txid with a token" },
      flow: { kk: "Дауыс беру жоқ; жиынтық көмек деректері", ru: "Голосования нет; сводные данные о помощи", en: "No voting; aggregate impact data" },
      payouts: { kk: "Хеш-тізбекті аудит журналы; желіде төлем жоқ", ru: "Журнал аудита с цепочкой хешей; выплат в сети нет", en: "Hash-chained audit log; no payouts on chain" },
      ballot: NOVOTE,
      txid: { kk: "README-де жоқ; демо науқандар симуляция", ru: "В README нет; демо-кампании симулированы", en: "None in the README; demo campaigns are simulated" },
      mainnet: { kk: "Жоқ: mainnet кодта өшірілген", ru: "Нет: mainnet отключён в коде", en: "No: mainnet is disabled in code" },
      tests: { kk: "Backend 16 (pytest) + Vitest", ru: "Backend 16 (pytest) + Vitest", en: "16 backend (pytest) + Vitest" },
      ai: NOPE,
      stronger: { kk: "Таңдап ашылатын SD-JWT донор ID; дереккөзі бар нақты қорлар каталогы", ru: "ID донора SD-JWT с выборочным раскрытием; каталог реальных фондов с источниками", en: "SD-JWT donor ID with selective disclosure; a directory of real charities with sources" } } },
    { name: "ZecWaiter", repo: "adilbayevmiras/zecwaiter", c: {
      confirm: { kk: "Кафенің тек қарау кілті бар сервері (UFVK), мемо бойынша", ru: "Сервер кафе только с ключом просмотра (UFVK), по мемо", en: "The café's watch-only server (UFVK), matched by memo" },
      flow: { kk: "Дауыс беру жоқ; тапсырыс асханаға кетеді", ru: "Голосования нет; заказ уходит на кухню", en: "No voting; the order goes to the kitchen" },
      payouts: { kk: "Толық төленбеу белгіленеді", ru: "Недоплата помечается", en: "Underpayment is flagged" },
      ballot: NOVOTE,
      txid: { kk: "Testnet cb94a99c…, блок 4 762 850", ru: "Testnet cb94a99c…, блок 4 762 850", en: "Testnet cb94a99c…, block 4,762,850" },
      mainnet: { kk: "Жоқ: тек testnet", ru: "Нет: только testnet", en: "No: testnet only" },
      tests: { kk: "npm test (саны көрсетілмеген)", ru: "npm test (число не указано)", en: "npm test (count not stated)" },
      ai: { kk: "ЖИ Overpay кредиттерімен төленеді; ZEC-тен кредитке өту — келесі қадам", ru: "ИИ оплачивается кредитами Overpay; ZEC в кредиты — следующий шаг", en: "AI is paid from Overpay credits; ZEC into credits is a next step" },
      stronger: { kk: "Сатып алудың толық жолы: чаттағы тапсырыс, теңгедегі баға, асхана экраны", ru: "Полный путь покупки: заказ в чате, цена в тенге, экран кухни", en: "A complete shop flow: chat order, tenge price, kitchen screen" } } },
    { name: "ZecDesk", repo: "duesenbek/zecdesk", c: {
      confirm: { kk: "Оператордың zecd әмияны немесе қолмен тексерілген txid", ru: "Кошелёк zecd оператора или txid, проверенный вручную", en: "The operator's zecd wallet, or a txid checked by hand" },
      flow: { kk: "Дауыс беру жоқ; табылған ZEC ЖИ-ге төлейді", ru: "Голосования нет; заработанные ZEC оплачивают ИИ", en: "No voting; earned ZEC pays for AI" },
      payouts: { kk: "Шот мерзімі, қайталанған txid-тен қорғау, күндік шектеулер", ru: "Срок счёта, защита от повторного txid, дневные лимиты", en: "Invoice expiry, duplicate-txid guard, daily caps" },
      ballot: NOVOTE,
      txid: { kk: "README-де Overpay тапсырыс id-і; Zcash txid көрсетілмеген", ru: "В README id заказа Overpay; txid Zcash не указан", en: "An Overpay order id in the README; no Zcash txid listed" },
      mainnet: { kk: "Көрсетілмеген; QR-шоттар testnet-те", ru: "Не указано; QR-счета на testnet", en: "Not stated; QR invoices on testnet" },
      tests: { kk: "6 (pytest)", ru: "6 (pytest)", en: "6 (pytest)" },
      ai: { kk: "Иә: TreasuryManager ZEC-ті Overpay-ге өзі жібереді, шектеулермен", ru: "Да: TreasuryManager сам отправляет ZEC в Overpay, с лимитами", en: "Yes: TreasuryManager sends ZEC to Overpay by itself, with caps" },
      stronger: { kk: "ЖИ кредиттерін ZEC-пен автоматты толтыру (бізде қолмен); агенттерге HTTP 402 API", ru: "Автоматическое пополнение кредитов ИИ в ZEC (у нас вручную); HTTP 402 API для агентов", en: "Automatic ZEC reload of AI credits (ours is by hand); an HTTP 402 API for agents" } } },
    { name: "SealScore", repo: "mansurkenma54/sealscore", c: {
      confirm: { kk: "Қайырмалдық емес. Жазбаларды соңында жарияланған қарау кілті бар кез келген адам тексереді (deploy/check.sh)", ru: "Не пожертвования. Записи проверяет любой с ключом просмотра, опубликованным в конце (deploy/check.sh)", en: "Not donations. Anyone with the viewing key published at the end checks the records (deploy/check.sh)" },
      flow: NOPAY,
      payouts: { kk: "Апелляцияны блок бойынша таңдалған төреші қарайды, ескі баға сақталады", ru: "Апелляции решает выбранный по блоку судья, старая оценка сохраняется", en: "Appeals go to a judge drawn by a block; the old score is kept" },
      ballot: { kk: "Бағалар бәрі мөрлегенше жабық; төрешілер код көреді, сервер аттарды біледі", ru: "Оценки закрыты, пока все не запечатают; судьи видят коды, сервер знает имена", en: "Scores stay sealed until every judge seals; judges see codes, the server knows names" },
      txid: { kk: "Testnet, тізімі PROOF.md-де", ru: "Testnet, список в PROOF.md", en: "Testnet, listed in PROOF.md" },
      mainnet: { kk: "Жоқ: README бойынша нақты комиссияны әлі ешкім төлемеген", ru: "Нет: по README реальных комиссий ещё никто не платил", en: "No: the README says nobody has paid real fees yet" },
      tests: { kk: "86 (npm test)", ru: "86 (npm test)", en: "86 (npm test)" },
      ai: NOPE,
      stronger: { kk: "Апелляциясы бар толық олимпиада жолы және testnet-тегі тірі сайт", ru: "Полный путь олимпиады с апелляциями и живой сайт на testnet", en: "A complete olympiad flow with appeals, and a live public testnet site" } } },
    { name: "Zcash Trust", repo: "mshaim001-hue/zcash", c: {
      confirm: { kk: "Қайырмалдық емес. Тексеруші нот дәлелдерінің қол қойылған топтамасын тексереді (ZAIR, Halo2)", ru: "Не пожертвования. Проверяющий сверяет подписанный пакет доказательств нот (ZAIR, Halo2)", en: "Not donations. A reviewer checks a signed bundle of note proofs (ZAIR, Halo2)" },
      flow: NOPAY,
      payouts: NOPE,
      ballot: { kk: "Дауыс беру жоқ; әмиян мен баланс жасырын", ru: "Голосования нет; кошелёк и баланс скрыты", en: "No voting; the wallet and balance stay hidden" },
      txid: { kk: "Тек жергілікті regtest", ru: "Только локальный regtest", en: "Local regtest only" },
      mainnet: NOPE,
      tests: { kk: "HTTP smoke-тесттер (gate3/smoke.py), оң және теріс жағдайлар", ru: "HTTP smoke-тесты (gate3/smoke.py), верные и неверные случаи", en: "HTTP smoke suite (gate3/smoke.py), passing and failing cases" },
      ai: NOPE,
      stronger: { kk: "Әмиянды ашпай жұмсалмаған ноттардың ZK-дәлелі; біз оның орнына қарау кілтін жариялаймыз", ru: "ZK-доказательство неистраченных нот без раскрытия кошелька; мы вместо этого публикуем ключ просмотра", en: "A zero-knowledge proof of unspent notes without showing the wallet; we publish a viewing key instead" } } },
  ];
  var PROPS = ["confirm", "flow", "payouts", "ballot", "txid", "mainnet", "tests", "ai", "stronger"];

  // ---- who a fund like this fits: real organisations in Kazakhstan, from their own or official pages
  // (docs/WHO_IT_IS_FOR.md). Examples, not partners.
  var FITS = [
    { name: { kk: "«Қазақстан халқына» қоры", ru: "Фонд «Қазақстан халқына»", en: "Qazaqstan Halqyna foundation" }, url: "https://qazaqstanhalqyna.kz/", preset: "simple",
      why: { kk: "Қоғамдық қор: 2022–2024 жылдық есептері мен шарттар тізілімі жарияланған", ru: "Общественный фонд: публикует годовые отчёты 2022–2024 и реестр договоров", en: "Public foundation: publishes annual reports for 2022–2024 and a contracts registry" } },
    { name: { kk: "Қазақстан Қызыл Жарты Ай қоғамы", ru: "Казахстанское общество Красного Полумесяца", en: "Kazakhstan Red Crescent Society" }, url: "https://redcrescent.kz/ru/otchety", preset: "simple",
      why: { kk: "Гуманитарлық ұйым: 2013–2025 жылдық есептері, қайырмалдық порталы", ru: "Гуманитарная организация: годовые отчёты 2013–2025, портал пожертвований", en: "Humanitarian society: annual reports 2013–2025, a donation portal" } },
    { name: { kk: "«Дара» қайырымдылық қоры", ru: "Благотворительный фонд «Дара»", en: "Dara Charitable Foundation" }, url: "https://dara.kz/", preset: "simple",
      why: { kk: "Жетім балалар мен ерекше балалары бар отбасыларға көмек; онлайн қайырмалдық", ru: "Помощь детям-сиротам и семьям детей с особыми потребностями; онлайн-пожертвования", en: "Helps orphans and families of children with special needs; online donations" } },
    { name: { kk: "Nazarbayev University: студенттік клубтар", ru: "Nazarbayev University: студенческие клубы", en: "Nazarbayev University student clubs" }, url: "https://nu.edu.kz/students/student-organization-clubs/student-clubs/", preset: "club",
      why: { kk: "120-дан астам клуб және Student Fund Budget Committee", ru: "Более 120 клубов и Student Fund Budget Committee", en: "More than 120 clubs and a Student Fund Budget Committee" } },
    { name: { kk: "NU Impact Foundation: Student Club Projects 2026", ru: "NU Impact Foundation: Student Club Projects 2026", en: "NU Impact Foundation: Student Club Projects 2026" }, url: "https://fund.nu.edu.kz/en/programs/student-initiatives/student-club-projects-2026/", preset: "grants",
      why: { kk: "Студенттік клуб жобаларын қолдайды: ұсыныстар мен кезеңдер форматы", ru: "Поддерживает проекты студенческих клубов: формат заявок и этапов", en: "Supports student club projects: a proposals-and-milestones format" } },
    { name: { kk: "Мектеп қамқоршылық кеңестері (Алматы)", ru: "Попечительские советы школ (Алматы)", en: "School boards of trustees (Almaty)" }, url: "https://www.gov.kz/org/almaty-edu/documents/details/1098437?lang=ru", preset: "club",
      why: { kk: "Директор қаражаттың түсуі мен жұмсалуы туралы кеңес пен ата-аналарға жыл сайын есеп береді", ru: "Директор ежегодно отчитывается о поступлении и расходовании средств перед попечительским советом и родителями", en: "The director reports yearly on money received and spent to the board of trustees and parents" } },
    { name: { kk: "Мүлік иелерінің бірлестіктері (МИБ / ОСИ)", ru: "Объединения собственников имущества (ОСИ)", en: "House owners' associations (OSI)" }, url: "https://www.gov.kz/org/almobl/press/news/details/1056862?lang=ru", preset: "club",
      why: { kk: "Ай сайынғы есеп иелерге келесі айдың 20-сына дейін, жалпыға көрінетін жерде", ru: "Ежемесячный отчёт собственникам до 20-го числа следующего месяца, в общедоступном месте", en: "A monthly report to owners by the 20th of the next month, posted where all can see it" } },
  ];

  function pick(o, lang) { return o[lang] || o.en; }
  function ext(url, text, h) { return '<a href="' + h.esc(url) + '" target="_blank" rel="noopener noreferrer">' + h.esc(text) + "</a>"; }

  function projectsSection(h) {
    var lang = h.lang;
    var head = '<thead><tr><th scope="col"><span class="sr-only">' + h.t("cmp_what") + "</span></th>" + PROJECTS.map(function (p) {
      return '<th scope="col">' + ext(GH + p.repo, p.name, h) + (p.ours ? ' <span class="hint">' + h.t("op_ours") + "</span>" : "") + "</th>";
    }).join("") + "</tr></thead>";
    var body = PROPS.map(function (k) {
      return '<tr><th scope="row">' + h.t("op_" + k) + "</th>" + PROJECTS.map(function (p) { return "<td>" + h.esc(pick(p.c[k], lang)) + "</td>"; }).join("") + "</tr>";
    }).join("");
    return '<section class="cmp-sec" aria-labelledby="cmp-op-h"><h2 id="cmp-op-h">' + h.t("op_h") + "</h2>" +
      '<p class="hint">' + h.t("op_lead") + "</p>" +
      '<div class="cmp-wrap" role="region" aria-labelledby="cmp-op-h" tabindex="0"><table class="cmp cmp-op"><caption class="sr-only">' + h.t("op_h") +
      "</caption>" + head + "<tbody>" + body + "</tbody></table></div></section>";
  }

  function fitsSection(h) {
    var lang = h.lang;
    return '<section class="cmp-sec" aria-labelledby="cmp-fit-h"><h2 id="cmp-fit-h">' + h.t("fit_h") + "</h2>" +
      '<p class="hint">' + h.t("fit_lead") + "</p><ul class=\"cmp-fit\">" + FITS.map(function (f) {
        return "<li>" + ext(f.url, pick(f.name, lang), h) + ": " + h.esc(pick(f.why, lang)) + ' <span class="hint">(--preset ' + h.esc(f.preset) + ")</span></li>";
      }).join("") + "</ul>" +
      '<p>' + h.t("fit_cmd") + '</p><pre><code>python -m tools newfund --name &quot;' + h.esc(h.t("fit_name")) + '&quot; --preset club --network test</code></pre></section>';
  }

  var api = { proposals: proposals, timeline: timeline, render: render, PROJECTS: PROJECTS, PROPS: PROPS, FITS: FITS };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.AqCompare = api;
})(typeof window !== "undefined" ? window : globalThis);
