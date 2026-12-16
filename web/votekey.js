/* Vote keys in the browser (same derivation as core/votekey.py, see CONTRACT.md).
   The seed never leaves this device: only the donor code, and later one revealed key per vote, are sent. */
(function (root) {
  "use strict";
  const CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  const CHAIN_LEN = 64;
  const ITERATIONS = 100000;
  const enc = new TextEncoder();
  const subtle = () => (root.crypto && root.crypto.subtle) || null;

  function crockford(bytes) {
    let out = "", acc = 0, bits = 0;
    for (const b of bytes) {
      acc = (acc << 8) | b; bits += 8;
      while (bits >= 5) { bits -= 5; out += CROCKFORD[(acc >> bits) & 31]; }
      acc &= (1 << bits) - 1;
    }
    return out;
  }

  function normalize(s) {
    const k = String(s || "").trim().toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
    if (k.length !== 16 || [...k].some((c) => !CROCKFORD.includes(c))) return null;
    return k;
  }

  function generateSeed() {
    const b = new Uint8Array(10);
    root.crypto.getRandomValues(b);
    return crockford(b);
  }

  const format = (seed) => seed.match(/.{4}/g).join("-");

  async function step(key) {
    const h = new Uint8Array(await subtle().digest("SHA-256", enc.encode("AQ1-vote-step|" + key)));
    return crockford(h.slice(0, 10));
  }

  async function keyAt(seed, level) {
    let k = seed;
    for (let i = 0; i < CHAIN_LEN - level; i++) k = await step(k);
    return k;
  }

  async function codeOfBase(base) {
    const s = subtle();
    const km = await s.importKey("raw", enc.encode(base), "PBKDF2", false, ["deriveBits"]);
    const bits = await s.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: enc.encode("AQ1-donor-code"), iterations: ITERATIONS }, km, 40);
    return crockford(new Uint8Array(bits));
  }

  const donorCode = async (seed) => codeOfBase(await keyAt(seed, 0));

  root.AQVoteKey = { CHAIN_LEN, available: () => !!subtle(), normalize, generateSeed, format, step, keyAt, donorCode };
})(typeof window !== "undefined" ? window : globalThis);
