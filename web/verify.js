/* Offline check of an auditor pack, the same steps as `python -m tools export --verify`
   (core/auditpack.py verify_pack). Web Crypto SHA-256 only: nothing is uploaded, no network call. */
(function (root) {
  "use strict";
  var FORMAT = "ashyq-qor-auditor-pack/1";
  var FILES = ["README.txt", "balance_check.json", "ledger.csv", "manifest.json", "proposals.csv"];
  var enc = new TextEncoder(), dec = new TextDecoder("utf-8", { fatal: true });

  async function sha256(bytes) {
    var h = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), s = "";
    for (var i = 0; i < h.length; i++) s += (h[i] < 16 ? "0" : "") + h[i].toString(16);
    return s;
  }
  function lf(b) {  // CRLF -> LF on bytes
    var o = [], i;
    for (i = 0; i < b.length; i++) if (!(b[i] === 13 && b[i + 1] === 10)) o.push(b[i]);
    return Uint8Array.from(o);
  }
  function csv(text) {  // RFC 4180: rows of objects keyed by the header, plus the file line of each row
    var rows = [], row = [], f = "", q = false, i, c, line = 1, start = 1;
    text = text.replace(/^\uFEFF/, "");
    for (i = 0; i < text.length; i++) {
      c = text[i];
      if (q) { if (c === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; } else { if (c === "\n") line++; f += c; } }
      else if (c === '"') q = true;
      else if (c === ",") { row.push(f); f = ""; }
      else if (c === "\n") { row.push(f); rows.push([row, start]); row = []; f = ""; line++; start = line; }
      else if (c !== "\r") f += c;
    }
    if (f !== "" || row.length) { row.push(f); rows.push([row, start]); }
    var head = rows.shift() || [[]];
    return rows.map(function (r) { var o = { _line: r[1] }; head[0].forEach(function (h, k) { o[h] = r[0][k] === undefined ? "" : r[0][k]; }); return o; });
  }

  async function unzip(buf) {  // stored and deflate entries; the browser's DecompressionStream, no library
    var v = new DataView(buf.buffer, buf.byteOffset, buf.byteLength), e = -1, i;
    for (i = buf.length - 22; i >= Math.max(0, buf.length - 65557); i--) if (v.getUint32(i, true) === 0x06054b50) { e = i; break; }
    if (e < 0) throw new Error("not a readable zip");
    var n = v.getUint16(e + 10, true), p = v.getUint32(e + 16, true), out = {}, names = [];
    for (i = 0; i < n; i++) {
      if (v.getUint32(p, true) !== 0x02014b50) throw new Error("not a readable zip");
      var method = v.getUint16(p + 10, true), size = v.getUint32(p + 20, true), nl = v.getUint16(p + 28, true),
        xl = v.getUint16(p + 30, true), cl = v.getUint16(p + 32, true), lo = v.getUint32(p + 42, true),
        name = dec.decode(buf.subarray(p + 46, p + 46 + nl));
      if (size > 20e6) throw new Error("entry too large");
      var d = lo + 30 + v.getUint16(lo + 26, true) + v.getUint16(lo + 28, true), raw = buf.subarray(d, d + size);
      if (method === 8) raw = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer());
      else if (method !== 0) throw new Error("unsupported zip method " + method);
      names.push(name); out[name] = raw;
      p += 46 + nl + xl + cl;
    }
    return { names: names, files: out };
  }

  // bytes of a pack file (zip or the exporter's JSON) -> {names, files:{name: Uint8Array}}
  async function read(bytes) {
    if (bytes[0] === 0x50 && bytes[1] === 0x4b) return unzip(bytes);
    var doc = JSON.parse(dec.decode(bytes)), files = {};
    if (!doc || typeof doc.files !== "object") throw new Error("no files in the JSON");
    Object.keys(doc.files).forEach(function (k) { files[k] = enc.encode(doc.files[k]); });
    return { names: Object.keys(files), files: files };
  }

  async function verify(pack) {
    var out = [], names = pack.names, files = pack.files, c = { rows: 0, donations: 0, votes: 0, spends: 0 };
    function add(st, name, detail) { out.push({ st: st, name: name, detail: detail || "" }); }
    function done() { return { ok: !out.some(function (l) { return l.st === "FAIL"; }), lines: out, counts: c }; }
    var want = FILES.slice().sort().join();
    if (names.slice().sort().join() !== want || new Set(names).size !== names.length) {
      add("FAIL", "file list", "expected " + FILES.join(", ") + "; found " + names.join(", ")); return done();
    }
    var man, listed;
    try {
      man = JSON.parse(dec.decode(files["manifest.json"]));
      if (man.format !== FORMAT) throw new Error("wrong format");
      listed = man.files;
    } catch (e) { add("FAIL", "manifest.json", "unreadable: " + e.message); return done(); }
    var endsOk = true;
    for (var k = 0; k < FILES.length; k++) {
      var n = FILES[k];
      if (n === "manifest.json") continue;
      var w = listed && listed[n] && listed[n].sha256, got = await sha256(files[n]);
      if (got === w) add("PASS", "sha256 " + n, got.slice(0, 16));
      else if (w && (await sha256(lf(files[n]))) === w) { files[n] = lf(files[n]); add("WARN", "sha256 " + n, "matches after converting Windows line endings (CRLF) back to LF"); }
      else { endsOk = false; add("FAIL", "sha256 " + n, "the file differs from the manifest: it was changed"); }
    }
    if (!endsOk) return done();
    try {
      var rows = csv(dec.decode(files["ledger.csv"])), raised = 0, spent = 0, byP = {}, seen = {};
      rows.forEach(function (r) {
        var at = "ledger.csv line " + r._line + " ";
        if (!/^\d+$/.test(r.amount_zat)) throw new Error(at + "field amount_zat is not a number");
        var a = Number(r.amount_zat);
        if (r.amount_zec !== Math.floor(a / 1e8) + "." + String(a % 1e8).padStart(8, "0")) throw new Error(at + "field amount_zec does not match amount_zat");
        var key = r.txid + "|" + r.direction;
        if (seen[key]) throw new Error(at + "field txid: row " + r.txid.slice(0, 12) + " listed twice");
        seen[key] = 1;
        if (r.direction === "in") { raised += a; if (r.memo_type === "donation") c.donations++; else if (r.memo_type === "vote") c.votes++; }
        else if (r.direction === "out") {
          spent += a;
          if (r.memo_type === "spend") c.spends++;
          if (r.proposal && r.memo_type === "spend" && !r.flag) byP[r.proposal] = (byP[r.proposal] || 0) + a;
        } else throw new Error(at + "field direction is " + JSON.stringify(r.direction));
      });
      var d = { raised_zat: raised, spent_zat: spent, balance_zat: raised - spent, rows: rows.length }, bad = [];
      c.rows = rows.length;
      Object.keys(d).forEach(function (f) { if (man.totals[f] !== d[f]) bad.push(f + ": manifest " + man.totals[f] + ", rows give " + d[f]); });
      add(bad.length ? "FAIL" : "PASS", "totals re-derived from ledger.csv",
        rows.length + " rows, raised " + raised + ", spent " + spent + ", balance " + d.balance_zat + " zat" + (bad.length ? "; differs in " + bad.join("; ") : ""));
      var bal = JSON.parse(dec.decode(files["balance_check.json"])), bc = bal.campaign;
      add(bc.slug === man.campaign && bc.raised_zat === raised && bc.spent_zat === spent && bc.balance_zat === d.balance_zat ? "PASS" : "FAIL",
        "balance_check.json campaign figures = ledger.csv", "");
      if (bal.status === "match") add("PASS", "wallet balance", "derived fund balance = wallet balance " + bal.wallet_balance_zat + " zat");
      else if (bal.status === "mismatch") add("FAIL", "wallet balance", "difference " + bal.difference_zat + " zat between the ledger and the wallet");
      else add("WARN", "wallet balance", "no watch-only wallet was compared when the pack was made");
      var props = csv(dec.decode(files["proposals.csv"])), badP = props.filter(function (p) { return Number(p.spent_zat) !== (byP[p.proposal] || 0); }).map(function (p) { return p.proposal; });
      add(badP.length ? "FAIL" : "PASS", "proposals.csv spent_zat = unflagged spends in ledger.csv", badP.length ? "differs for " + badP.join(", ") : props.length + " proposals");
      var fl = rows.filter(function (r) { return r.flag; }).map(function (r) { return r.txid.slice(0, 12); });
      if (fl.length) add("WARN", "flagged spends", "not counted against a proposal: " + fl.join(", "));
      var ch = man.audit.checks;
      add(man.audit.ok ? "PASS" : "FAIL", "audit result in the manifest", ch.filter(function (x) { return x.ok; }).length + "/" + ch.length + " checks");
    } catch (e) { c.rows = c.donations = c.votes = c.spends = 0; add("FAIL", "contents", "cannot re-derive the totals: " + e.message); }
    return done();
  }

  // the exporter's JSON ({format, files}) with one change inside a file: the "tampered sample"
  function tamper(doc, file, from, to) {
    var files = Object.assign({}, doc.files);
    if (files[file].indexOf(from) < 0) throw new Error("nothing to change");
    files[file] = files[file].replace(from, to);
    return enc.encode(JSON.stringify({ format: doc.format, files: files }));
  }

  var api = { read: read, verify: verify, tamper: tamper, sha256: sha256 };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.AqVerify = api;
})(typeof window !== "undefined" ? window : globalThis);
