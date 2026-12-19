// Runs web/verify.js against tests/verify_vectors.json (the same vectors tests/test_verify_in_browser.py checks in Python).
// usage: node tests/verify_check.js [packs.zip]   (the zip is the exporter's own, built by the Python test)
const fs = require("fs"), path = require("path");
// Node 18 (Ubuntu 24.04's apt package) has WebCrypto only under require("crypto"); browsers and Node 19+ have it global
if (!globalThis.crypto) globalThis.crypto = require("crypto").webcrypto;
const V = require("../web/verify.js");
const vec = JSON.parse(fs.readFileSync(path.join(__dirname, "verify_vectors.json"), "utf8"));
const sample = JSON.parse(fs.readFileSync(path.join(__dirname, "../web/sample-pack.json"), "utf8"));

async function mutate(doc, c) {
  const files = { ...doc.files };
  if (!files[c.file].includes(c.from)) throw new Error("vector does not apply");
  files[c.file] = files[c.file].replace(c.from, c.to);
  if (c.rehash) {
    const m = JSON.parse(files["manifest.json"]);
    m.files[c.file].sha256 = await V.sha256(new TextEncoder().encode(files[c.file]));
    files["manifest.json"] = JSON.stringify(m);
  }
  return new TextEncoder().encode(JSON.stringify({ format: doc.format, files }));
}
function same(got, want, label) {
  const g = got.lines.map((l) => [l.st, l.name]), w = want.lines.map((l) => [l[0], l[1]]);
  if (JSON.stringify(g) !== JSON.stringify(w)) throw new Error(label + ": lines differ\n" + JSON.stringify(g) + "\n" + JSON.stringify(w));
  want.lines.forEach((l, i) => { if (l[0] === "PASS" && l[2] !== null && got.lines[i].detail !== l[2]) throw new Error(label + ": detail " + got.lines[i].detail + " != " + l[2]); });
  if (got.ok !== want.ok || JSON.stringify(got.counts) !== JSON.stringify(want.counts)) throw new Error(label + ": ok/counts differ");
}
(async () => {
  for (const c of vec.cases) {
    const bytes = c.mutate ? await mutate(sample, c.mutate) : fs.readFileSync(path.join(__dirname, "../web/sample-pack.json"));
    same(await V.verify(await V.read(bytes)), c.expect, c.name);
    console.log("ok", c.name);
  }
  if (process.argv[2]) {
    same(await V.verify(await V.read(new Uint8Array(fs.readFileSync(process.argv[2])))), vec.cases[0].expect, "zip");
    console.log("ok zip");
  }
})().catch((e) => { console.error(e.message); process.exit(1); });
