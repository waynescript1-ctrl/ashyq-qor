"""A payout needs 2 of 3 treasurers: FROST authorization of an approved spend (docs/FROST.md).

The treasurers hold shares of one RedPallas key, made by a distributed key generation with the Zcash
Foundation's FROST crates (``tools/frost``, ``reddsa::frost::redpallas``, re-randomized FROST, the
ciphersuite Orchard spend authorization uses). Before the fund pays a proposal, any two of them sign
one message that names exactly that spend:

    ashyq-qor payout authorization v1
    network: <network>
    fund: <campaign slug>
    proposal: P<id>
    milestone: M<n> | -
    amount_zat: <amount>
    recipient: <address>
    decision: <sha256 of the decision: the anchored proposal text and its final, approved tally>

:func:`require_payout_authorization` refuses the payout unless the signature verifies under the fund's
published group key, re-randomized by the authorization's randomizer (``rk = vk + alpha * B``, as an
Orchard spend does), the message is exactly that spend, the tally it names is approved and final, and the
same authorization has not paid before. :func:`audit_payouts` checks every payout on the chain the same
way, from the ``FROST:<id>`` word in its receipt.

The signature check here is pure Python (Pallas arithmetic, BLAKE2b-512 with the personalization
``Zcash_RedPallasH``), independent of the Rust signer; ``tests/test_frost_auth.py`` checks one against
the other.

What this is not: the transaction itself is still signed by the fund's one wallet key. FROST authorizes
the payout in this governance layer; the fund wallet's on-chain spend is not FROST-signed. Spends signed on chain
by 2 of 3 with FROST, from a separate testnet account, are tools/frost_spend and core/frost_spend.py
(docs/FROST.md, "On-chain spend").
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
CRATE = ROOT / "tools" / "frost"
MESSAGE_HEAD = "ashyq-qor payout authorization v1"
AUTH_FORMAT = "ashyq-frost-auth/1"
DECISION_FORMAT = "ashyq-qor-decision/1"
AUTH_WORD = "FROST"
AUTH_ID_LEN = 16
_AUTH_WORD_RE = re.compile(rf"(?:^|[\s|]){AUTH_WORD}:([0-9a-f]{{{AUTH_ID_LEN}}})(?=$|\s)")

# Pallas (y^2 = x^3 + 5 over F_p, prime order q)
P = 0x40000000000000000000000000000000224698FC094CF91B992D30ED00000001
Q = 0x40000000000000000000000000000000224698FC0994A8DD8C46EB2100000001
# Orchard SpendAuth basepoint = GroupHash("z.cash:Orchard", "G"); ``ashyq-frost basepoint`` prints the same bytes
SPENDAUTH_BASEPOINT = bytes.fromhex("63c975b884721a8d0ca1707be30c7f0c5f445f3e7c188d3b06d6f128b32355b7")
PERSONAL = b"Zcash_RedPallasH"


# Why a payout is refused (and the audit fails it): the rows of docs/RULES_MAP.md ("FROST payout authorization").
WHY = {
    "no_authorization": "no FROST authorization",
    "below_threshold": "treasurers, ",  # "signed by 1 of 3 treasurers, 2 needed"
    "other_spend": "the authorization is for another spend",
    "bad_signature": "the signature does not verify under the group key",
    "other_group": "signed under another group key than the fund publishes",
    "reused": "already paid a payout",
    "not_approved": "not approved",
    "not_final": "is approved but not final",
    "unpublished": "but no such authorization was published",
}


class PayoutRefused(ValueError):
    """The payout is refused: no valid 2-of-3 FROST authorization for exactly this spend."""

    def __init__(self, reasons: list[str]):
        super().__init__("payout refused: " + "; ".join(reasons))
        self.reasons = reasons


# ---- Pallas, affine coordinates (None is the identity) -------------------------------------------------------------

Point = tuple[int, int] | None


def _add(a: Point, b: Point) -> Point:
    if a is None:
        return b
    if b is None:
        return a
    (x1, y1), (x2, y2) = a, b
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = 3 * x1 * x1 * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def _mul(k: int, pt: Point) -> Point:
    out: Point = None
    k %= Q
    while k:
        if k & 1:
            out = _add(out, pt)
        pt = _add(pt, pt)
        k >>= 1
    return out


def _sqrt(a: int) -> int | None:
    """Tonelli-Shanks (p - 1 = 2^32 * t)."""
    a %= P
    if a == 0:
        return 0
    if pow(a, (P - 1) // 2, P) != 1:
        return None
    s, t = 0, P - 1
    while t % 2 == 0:
        s, t = s + 1, t // 2
    z = 2
    while pow(z, (P - 1) // 2, P) != P - 1:
        z += 1
    m, c, r, u = s, pow(z, t, P), pow(a, (t + 1) // 2, P), pow(a, t, P)
    while u != 1:
        i, uu = 0, u
        while uu != 1:
            uu, i = uu * uu % P, i + 1
        b = pow(c, 1 << (m - i - 1), P)
        m, c, r, u = i, b * b % P, r * b % P, u * b * b % P
    return r


def decode_point(buf: bytes) -> Point:
    """Pallas point from its 32-byte encoding (x little-endian, the top bit is the sign of y); raises ValueError."""
    if len(buf) != 32:
        raise ValueError("a point is 32 bytes")
    sign = buf[31] >> 7
    x = int.from_bytes(buf, "little") & ((1 << 255) - 1)
    if x >= P:
        raise ValueError("x is not reduced")
    if x == 0 and sign == 0:
        return None
    y = _sqrt(x * x * x + 5)
    if y is None:
        raise ValueError("not on the curve")
    if y & 1 != sign:
        y = P - y
    if y & 1 != sign:
        raise ValueError("bad sign bit")
    return x, y


def encode_point(pt: Point) -> bytes:
    if pt is None:
        return bytes(32)
    x, y = pt
    return (x | ((y & 1) << 255)).to_bytes(32, "little")


BASE = decode_point(SPENDAUTH_BASEPOINT)


def randomize_key(vk: bytes, randomizer: bytes) -> bytes:
    """``rk = vk + alpha * B``: the re-randomized key an Orchard spend is checked against."""
    alpha = int.from_bytes(randomizer, "little")
    if len(randomizer) != 32 or alpha >= Q:
        raise ValueError("the randomizer is not a scalar")
    return encode_point(_add(decode_point(vk), _mul(alpha, BASE)))


def verify_redpallas(vk: bytes, msg: bytes, sig: bytes) -> bool:
    """RedPallas SpendAuth verification: ``[s]B == R + [c]vk`` with ``c = H*(R || vk || msg)``."""
    try:
        if len(sig) != 64:
            return False
        a = decode_point(vk)
        r = decode_point(sig[:32])
        s = int.from_bytes(sig[32:], "little")
        if a is None or r is None or s >= Q:
            return False
        h = hashlib.blake2b(sig[:32] + vk + msg, digest_size=64, person=PERSONAL).digest()
        c = int.from_bytes(h, "little") % Q
        return _mul(s, BASE) == _add(r, _mul(c, a))
    except ValueError:
        return False


# ---- the message ----------------------------------------------------------------------------------------------------

def decision_digest(proposal: Any, tally: Any) -> str:
    """sha256 of what the vote decided: the anchored proposal text, its anchor, and the final tally. A veto, a
    different text or a recount gives another digest, so an authorization signed before it no longer matches."""
    from .governance import proposal_digest

    anchor = getattr(tally, "anchor", None) or {}
    doc = {"format": DECISION_FORMAT, "proposal_digest": proposal_digest(proposal),
           "anchor_txid": anchor.get("txid"), "status": tally.status, "finalized": bool(tally.finalized),
           "deadline_height": proposal.deadline_height, "yes_zat": tally.yes_zat, "no_zat": tally.no_zat,
           "abstain_zat": getattr(tally, "abstain_zat", 0)}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Spend:
    """One payout, as the fund is about to send it."""

    network: str
    fund: str
    proposal_id: int
    amount_zat: int
    recipient: str
    decision: str
    milestone: int | None = None

    def fields(self) -> dict[str, str]:
        return {"network": self.network, "fund": self.fund, "proposal": f"P{self.proposal_id}",
                "milestone": f"M{self.milestone}" if self.milestone else "-", "amount_zat": str(int(self.amount_zat)),
                "recipient": self.recipient, "decision": self.decision}

    def message(self) -> bytes:
        for k, v in self.fields().items():
            if not v or "\n" in v or "\r" in v:
                raise ValueError(f"{k} must be one non-empty line")
        return ("\n".join([MESSAGE_HEAD, *(f"{k}: {v}" for k, v in self.fields().items())]) + "\n").encode()


def spend_for(network: str, proposal: Any, tally: Any, amount_zat: int, recipient: str,
              milestone: int | None = None) -> Spend:
    return Spend(network=network, fund=proposal.campaign_slug, proposal_id=proposal.id, amount_zat=int(amount_zat),
                 recipient=recipient, decision=decision_digest(proposal, tally), milestone=milestone)


def parse_message(msg: bytes) -> dict[str, str]:
    lines = msg.decode("utf-8", "replace").rstrip("\n").split("\n")
    if not lines or lines[0] != MESSAGE_HEAD:
        return {}
    return dict(ln.split(": ", 1) for ln in lines[1:] if ": " in ln)


def auth_id(auth: dict[str, Any]) -> str:
    """Short public id of an authorization (sha256 of its signature): the receipt names it as ``FROST:<id>``."""
    return hashlib.sha256(bytes.fromhex(str(auth.get("signature", "")))).hexdigest()[:AUTH_ID_LEN]


def auth_word(auth: dict[str, Any]) -> str:
    return f"{AUTH_WORD}:{auth_id(auth)}"


def parse_auth_word(text: str | None) -> str | None:
    m = _AUTH_WORD_RE.search(text or "")
    return m.group(1) if m else None


# ---- the check ------------------------------------------------------------------------------------------------------

@dataclass
class AuthCheck:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    id: str = ""
    signers: list[int] = field(default_factory=list)
    threshold: int = 0
    n: int = 0

    def label(self) -> str:
        if self.ok:
            return f"authorized by {len(self.signers)} of {self.n} treasurers ({', '.join(map(str, self.signers))})"
        return "not authorized: " + "; ".join(self.reasons)


def check_authorization(auth: dict[str, Any] | None, group: dict[str, Any], spend: Spend,
                        used: Iterable[str] = ()) -> AuthCheck:
    """Every reason the payout must not go out; ``ok`` when there is none."""
    if not auth:
        return AuthCheck(False, ["no FROST authorization"])
    why: list[str] = []
    t, n = int(group.get("threshold") or 0), int(group.get("n") or 0)
    signers = sorted({int(s) for s in auth.get("signers") or []})
    res = AuthCheck(False, why, auth_id(auth) if auth.get("signature") else "", signers, t, n)
    if auth.get("format") != AUTH_FORMAT:
        why.append(f"format is not {AUTH_FORMAT}")
    if t < 2 or n < t:
        why.append(f"the group is not a threshold group ({t} of {n})")
    if str(auth.get("group_vk", "")).lower() != str(group.get("group_vk", "")).lower():
        why.append("signed under another group key than the fund publishes")
    if len(signers) < t or any(not 1 <= s <= n for s in signers):
        why.append(f"signed by {len(signers)} of {n} treasurers, {t} needed")
    try:
        msg = bytes.fromhex(str(auth.get("message_hex", "")))
    except ValueError:
        msg = b""
    want = spend.message()
    if msg != want:
        got = parse_message(msg)
        diff = [k for k, v in spend.fields().items() if got.get(k) != v]
        short = (lambda k, v: v[:12] + "…" if k == "decision" and len(v) > 12 else v)
        why.append("the authorization is for another spend (" + ", ".join(
            f"{k} {short(k, got.get(k, '?'))} != {short(k, spend.fields()[k])}" for k in diff) + ")" if diff
            else "the authorization message is not this spend")
    try:
        rk = randomize_key(bytes.fromhex(str(group.get("group_vk", ""))), bytes.fromhex(str(auth.get("randomizer", ""))))
        sig_ok = verify_redpallas(rk, want, bytes.fromhex(str(auth.get("signature", ""))))
    except ValueError:
        sig_ok = False
    if not sig_ok:
        why.append("the signature does not verify under the group key")
    if res.id and res.id in set(used):
        why.append(f"authorization {res.id} already paid a payout")
    res.ok = not why
    return res


def require_payout_authorization(auth: dict[str, Any] | None, group: dict[str, Any], *, network: str, proposal: Any,
                                 tally: Any, amount_zat: int, recipient: str, milestone: int | None = None,
                                 used: Iterable[str] = ()) -> AuthCheck:
    """Raise :class:`PayoutRefused` unless the proposal is approved and final and ``auth`` is a valid 2-of-3 FROST
    authorization of exactly this payout, not used before. Call it before the transaction is built."""
    reasons = []
    if tally.status != "approved":
        reasons.append(f"P{proposal.id} is {tally.status}, not approved")
    elif not tally.finalized:
        reasons.append(f"P{proposal.id} is approved but not final")
    chk = check_authorization(auth, group, spend_for(network, proposal, tally, amount_zat, recipient, milestone), used)
    reasons += chk.reasons
    if reasons:
        raise PayoutRefused(reasons)
    return chk


FEE_MAX_ZAT = 50_000  # ZIP 317 fee headroom, as infra/live.py FEE_RESERVE_ZAT


def audit_payouts(tallies: dict[int, Any], auths: Iterable[dict[str, Any]], group: dict[str, Any], *,
                  network: str, fee_max_zat: int = 0) -> list[dict[str, Any]]:
    """One row per payout on the chain: the authorization its receipt names and whether it is valid for that
    payout (proposal, milestone, amount, the decision, the recipient the proposal names). An authorization
    counts for one payout only.

    A wallet's outgoing row is the payment plus the network fee (core/chain_zecd.py), and the fee is set by the
    wallet when it builds the transaction, after the treasurers signed. With ``fee_max_zat`` the row may be at
    most that much above the authorized amount; the difference is reported as ``fee_zat``. 0 (the MockChain,
    which has no fees) means the amounts must be equal."""
    by_id = {auth_id(a): a for a in auths if a.get("signature")}
    used: list[str] = []
    rows = []
    for pid, t in sorted(tallies.items()):
        for s in t.spends:
            aid = parse_auth_word(s.get("note"))
            a = by_id.get(aid) if aid else None
            amount, fee = s["amount_zat"], 0
            try:
                authorized = int(parse_message(bytes.fromhex(str((a or {}).get("message_hex", "")))).get("amount_zat"))
            except (TypeError, ValueError):
                authorized = None
            if authorized is not None and 0 < amount - authorized <= fee_max_zat:
                amount, fee = authorized, amount - authorized
            sp = spend_for(network, t.proposal, t, amount, t.proposal.recipient, s.get("milestone"))
            chk = check_authorization(a, group, sp, used)
            if a is None and aid:
                chk.reasons = [f"FROST:{aid} named, but no such authorization was published"]
            if chk.ok:
                used.append(chk.id)
            rows.append({"txid": s["txid"], "block_height": s.get("block_height"), "proposal_id": pid,
                         "milestone": s.get("milestone"), "amount_zat": amount, "fee_zat": fee, "auth_id": aid,
                         "ok": chk.ok, "signers": chk.signers, "threshold": chk.threshold, "n": chk.n,
                         "reasons": chk.reasons})
    return rows


def load_frost_doc(path: str | Path) -> dict[str, Any]:
    """The fund's public FROST record: ``{"group": {...}, "campaigns": [slug, ...], "authorizations": [...]}``, as a
    file of its own or as the key ``frost`` of a fund file (infra/live.py writes it there). Raises ValueError."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    doc = doc.get("frost", doc) if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or not isinstance(doc.get("group"), dict) or not doc["group"].get("group_vk"):
        raise ValueError(f"{path}: no FROST group (expected the key 'frost' with a 'group')")
    if not isinstance(doc.get("campaigns") or [], list) or not isinstance(doc.get("authorizations") or [], list):
        raise ValueError(f"{path}: 'campaigns' and 'authorizations' must be lists")
    return doc


def audit_lines(txs: Iterable[Any], slugs: Iterable[str], proposals: Iterable[Any], as_of: int,
                frost_doc: dict[str, Any], *, network: str) -> list[tuple[str, bool, str]]:
    """One audit line per payout of the campaigns the FROST record covers: the payout txid next to the
    authorization its receipt names, and whether that authorization is a valid 2-of-3 signature of exactly that
    payout (:func:`audit_payouts`). Campaigns the record does not list are not checked (their payouts predate it)."""
    from .audit import _order, at_height, classify_all
    from .governance import tally_all

    camps = set(frost_doc.get("campaigns") or [])
    props = [p for p in proposals if p.campaign_slug in camps]
    rows = sorted(classify_all(at_height(txs, as_of), set(slugs)), key=_order)
    tallies = tally_all(props, rows, as_of)
    lines = []
    for r in audit_payouts(tallies, frost_doc.get("authorizations") or [], frost_doc["group"], network=network,
                           fee_max_zat=FEE_MAX_ZAT):
        ms = f" M{r['milestone']}" if r.get("milestone") else ""
        what = (f"by {len(r['signers'])} of {r['n']} treasurers ({', '.join(map(str, r['signers']))})" if r["ok"]
                else "; ".join(r["reasons"]))
        fee = f" + fee {r['fee_zat']}" if r.get("fee_zat") else ""
        lines.append((f"P{r['proposal_id']}{ms} payout authorized by FROST {r['threshold']} of {r['n']}", r["ok"],
                      f"tx {r['txid']} block {r['block_height']} {r['amount_zat']} zat{fee}, "
                      f"{AUTH_WORD}:{r['auth_id'] or '-'} {what}"))
    if not lines:
        lines.append((f"payouts authorized by FROST ({', '.join(sorted(camps)) or 'no campaign'})", True,
                      "no payout yet"))
    return lines


# ---- the Rust signer (tools/frost) ----------------------------------------------------------------------------------

def find_cargo() -> str | None:
    found = shutil.which("cargo")
    if found:
        return found
    for name in ("cargo.exe", "cargo"):
        p = Path.home() / ".cargo" / "bin" / name
        if p.exists():
            return str(p)
    return None


def signer_binary() -> Path | None:
    env = os.environ.get("ASHYQ_FROST_BIN")
    if env and Path(env).exists():
        return Path(env)
    for name in ("ashyq-frost.exe", "ashyq-frost"):
        p = CRATE / "target" / "release" / name
        if p.exists():
            return p
    return None


def build_signer(quiet: bool = True) -> Path | None:
    """``cargo build --release --locked`` in tools/frost; None when cargo is not installed."""
    b = signer_binary()
    if b is not None:
        return b
    cargo = find_cargo()
    if cargo is None:
        return None
    subprocess.run([cargo, "build", "--release", "--locked", *(["-q"] if quiet else [])], cwd=CRATE, check=True)
    return signer_binary()


class Treasurers:
    """The three treasurers, each share in its own file of one folder. Without ``folder`` (a demo) the folder is
    temporary and deleted on close; with it (a live run: a gitignored folder under infra/secrets) the shares are
    made once by the key generation and kept, so later payouts are signed with the same group key."""

    def __init__(self, binary: Path, n: int = 3, t: int = 2, folder: Path | None = None):
        self.bin = binary
        self._tmp = None if folder is not None else tempfile.TemporaryDirectory(prefix="ashyq-frost-")
        self.dir = Path(folder) if folder is not None else Path(self._tmp.name)
        self.dir.mkdir(parents=True, exist_ok=True)
        if not (self.dir / "group.json").exists():
            r = self._run("keygen", "--dir", str(self.dir), "--n", str(n), "--t", str(t))
            if r.returncode != 0:
                raise RuntimeError(f"keygen failed: {r.stderr.strip()}")
        self.group = {k: v for k, v in json.loads((self.dir / "group.json").read_text()).items()}

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.bin), *args], capture_output=True, text=True)

    def _sign(self, how: str, who: list[str], msg: bytes) -> dict[str, Any]:
        m, out = self.dir / "message.txt", self.dir / "auth.json"
        m.write_bytes(msg)
        r = self._run(how, "--dir", str(self.dir), *who, "--message-file", str(m), "--out", str(out))
        if r.returncode != 0:
            raise PayoutRefused([r.stderr.strip().removeprefix("ashyq-frost: ").removeprefix("refused: ")
                                 or f"{how} failed"])
        return json.loads(out.read_text())

    def sign(self, spend: Spend, signers: Iterable[int]) -> dict[str, Any]:
        """Round 1 and 2 by the named treasurers, aggregated; raises PayoutRefused below the threshold."""
        return self._sign("sign", ["--signers", ",".join(map(str, signers))], spend.message())

    def lone(self, spend: Spend, signer: int) -> dict[str, Any]:
        """What one treasurer can sign alone (not valid under the group key)."""
        return self._sign("lone", ["--signer", str(signer)], spend.message())

    def public_group(self) -> dict[str, Any]:
        return {k: self.group[k] for k in ("format", "ciphersuite", "keygen", "threshold", "n", "group_vk",
                                            "verifying_shares")}

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
        else:  # a kept folder: only the shares and the group stay, not the last message and authorization
            for name in ("message.txt", "auth.json"):
                (self.dir / name).unlink(missing_ok=True)

    def __enter__(self) -> "Treasurers":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
